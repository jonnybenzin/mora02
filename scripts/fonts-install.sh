#!/bin/bash
# Install the fonts from assets/fonts system-wide, and clear away every other
# installed copy of the same families so that each family exists exactly once.
#
#   sudo scripts/fonts-install.sh check      # report only, changes nothing
#   sudo scripts/fonts-install.sh install    # clean up, install, report
#
# Why system-wide: the fonts must look the same for every account on the
# machine, including the one that runs the headless browser for screenshots.
# A font installed for one user only is a substitute font for all others.
#
# Old copies are moved to a backup folder, never deleted. Files that belong
# to a distribution package are left alone and reported instead: removing
# them by hand would only last until the next package update.
#
# Exit code: 0 = every family installed once, from the right place.
#            1 = something is missing, duplicated or does not match.

set -u
# A failing font query must not look like "nothing installed".
set -o pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$REPO/assets/fonts"
# Overridable so the script can be tried out without touching the system.
DEST="${MORA02_FONT_DEST:-/usr/local/share/fonts/mora02}"

# Families this script owns, matched against the primary family name.
# Older releases put the weight into the family name ("Geist Thin"), and a
# webfont upload elsewhere may have dropped the space ("JetBrainsMono"), so
# the match is on the prefix. Patched derivatives are a different product
# and are never touched.
OWNED='^(Geist|Newsreader|JetBrains ?Mono)( .*)?$'
NOT_OWNED='Nerd|(^| )NF( |$)|Powerline'

MODE="${1:-check}"

# Under sudo the fonts that matter are the ones the invoking user sees.
# SUDO_USER alone is not proof of that: it is also set in a shell that was
# entered through sudo as an unprivileged user, which cannot switch back.
if [ "$(id -u)" -eq 0 ] && [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ]; then
    TARGET_USER="$SUDO_USER"
else
    TARGET_USER="$(id -un)"
fi
USER_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"

as_user() {
    if [ "$(id -un)" = "$TARGET_USER" ]; then "$@"; else sudo -u "$TARGET_USER" "$@"; fi
}

# Prints "file<TAB>family" for every installed font of an owned family.
installed_fonts() {
    as_user fc-list --format '%{file}\t%{family[0]}\n' \
        | awk -F'\t' -v own="$OWNED" -v skip="$NOT_OWNED" \
            '$2 ~ own && $2 !~ skip' \
        | sort -u
}

verify_source() {
    if [ ! -f "$SRC/SHA256SUMS" ]; then
        echo "fonts: $SRC/SHA256SUMS is missing." >&2
        return 1
    fi
    if ! (cd "$SRC" && sha256sum -c --quiet SHA256SUMS); then
        echo "fonts: the source folder does not match its checksums." >&2
        return 1
    fi
    echo "source    ok   $(find "$SRC" -name '*.ttf' | wc -l) files match SHA256SUMS"
}

# Compares what is installed with what the source folder holds.
report() {
    local rc=0 family want have dirs
    local listing
    if ! listing="$(installed_fonts)"; then
        echo "fonts: could not query the installed fonts." >&2
        return 1
    fi

    echo
    printf '%-18s %-6s %-6s %s\n' "FAMILY" "WANT" "HAVE" "INSTALLED IN"
    while IFS=$'\t' read -r want family; do
        have="$(printf '%s\n' "$listing" \
            | awk -F'\t' -v f="$family" -v d="$DEST/" \
                '$2 == f && index($1, d) == 1' | wc -l)"
        dirs="$(printf '%s\n' "$listing" \
            | awk -F'\t' -v f="$family" '$2 == f {print $1}' \
            | xargs -r -d '\n' -n1 dirname | sort -u | paste -sd' ')"
        printf '%-18s %-6s %-6s %s\n' "$family" "$want" "$have" "${dirs:--}"
        [ "$have" -eq "$want" ] || rc=1
    done < <(find "$SRC" -name '*.ttf' -print0 \
        | xargs -0 fc-scan --format '%{family[0]}\n' \
        | sort | uniq -c | awk '{n=$1; $1=""; sub(/^ /,""); print n "\t" $0}')

    # Anything of an owned family outside the target folder is a duplicate
    # or a leftover, and makes the rendering depend on lookup order.
    local strays
    strays="$(printf '%s\n' "$listing" \
        | awk -F'\t' -v d="$DEST/" 'NF && index($1, d) != 1')"
    if [ -n "$strays" ]; then
        rc=1
        echo
        echo "Other installed copies of these families:"
        printf '%s\n' "$strays" | awk -F'\t' '{printf "  %-22s %s\n", $2, $1}'
    fi

    echo
    if [ "$rc" -eq 0 ]; then
        echo "fonts: clean - every family is installed once, from $DEST"
    else
        echo "fonts: not clean - see above."
    fi
    return "$rc"
}

# Moves stray copies into a backup folder that mirrors their old paths.
clear_strays() {
    local listing file family pkg
    local -a movable=() packaged=()
    if ! listing="$(installed_fonts)"; then
        echo "fonts: could not query the installed fonts." >&2
        return 1
    fi

    while IFS=$'\t' read -r file family; do
        [ -n "$file" ] || continue
        case "$file" in "$DEST"/*) continue ;; esac
        if pkg="$(dpkg -S "$file" 2>/dev/null)"; then
            packaged+=("${pkg%%:*}")
        else
            movable+=("$file")
        fi
    done <<< "$listing"

    if [ "${#packaged[@]}" -gt 0 ]; then
        echo
        echo "Owned by a distribution package, left alone. Remove with:"
        printf '%s\n' "${packaged[@]}" | sort -u | sed 's/^/  sudo apt remove /'
    fi

    [ "${#movable[@]}" -gt 0 ] || return 0

    local backup="$USER_HOME/.local/share/fonts-removed-$(date +%y%m%d-%H%M)"
    echo
    echo "These ${#movable[@]} files will be moved to $backup:"
    printf '  %s\n' "${movable[@]}"
    echo
    read -r -p "Move them? [y/N] " answer
    case "$answer" in
        y|Y|j|J) ;;
        *) echo "fonts: nothing moved, stopping."; return 1 ;;
    esac

    for file in "${movable[@]}"; do
        mkdir -p "$backup$(dirname "$file")"
        mv -- "$file" "$backup$file"
    done
    chown -R "$TARGET_USER": "$backup" 2>/dev/null
    echo "moved     ok   ${#movable[@]} files"
}

# The target folder is a mirror of the source: what is no longer in the
# source must not stay installed.
install_fonts() {
    local dir name
    mkdir -p "$DEST" || return 1
    for dir in "$SRC"/*/; do
        name="$(basename "$dir")"
        rm -rf -- "${DEST:?}/$name"
        mkdir -p "$DEST/$name"
        install -m 644 "$dir"*.ttf "$dir"OFL.txt "$DEST/$name/" || return 1
    done
    echo "installed ok   $(find "$DEST" -name '*.ttf' | wc -l) files in $DEST"

    fc-cache -f >/dev/null 2>&1
    as_user fc-cache -f >/dev/null 2>&1
}

case "$MODE" in
    check)
        verify_source || exit 1
        report
        ;;
    install)
        mkdir -p "$DEST" 2>/dev/null
        if [ ! -w "$DEST" ]; then
            echo "fonts: no write access to $DEST - run this with sudo." >&2
            exit 1
        fi
        verify_source || exit 1
        clear_strays || exit 1
        install_fonts || exit 1
        report
        ;;
    *)
        echo "usage: $0 check|install" >&2
        exit 2
        ;;
esac
