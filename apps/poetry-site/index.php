<?php
/* The public poetry page. It takes nothing from a visitor: no form, no parameter, no cookie.
 * PHP is here for one thing, the text of the poem on air, so that whoever reads the page without
 * running it (an assistant, a search engine) finds the poem the codes are showing. Everything
 * else is js/poetry.js. scripts/poetry-site.py builds and uploads the folder. */

/* The slot on air, as `locate` in js/poetry.js finds it: after the last one it goes round from
 * slots[loop] on. */
function slot_on_air(array $plan, int $now): string
{
    $slots = $plan['slots'];
    $last = $slots[count($slots) - 1];
    $end = $last['at'] + $last['ms'];
    $from = $slots[$plan['loop']]['at'];
    if ($now >= $end && $end > $from) {
        $now -= (intdiv($now - $end, $end - $from) + 1) * ($end - $from);
    }
    foreach ($slots as $slot) {
        if ($now < $slot['at'] + $slot['ms']) {
            return $slot['name'];
        }
    }
    return $last['name'];
}

function read_json(string $file): ?array
{
    $text = is_file($file) ? file_get_contents($file) : false;
    $data = $text === false ? null : json_decode($text, true);
    return is_array($data) ? $data : null;
}

function poem_on_air(string $folder, int $now): string
{
    $plan = read_json("$folder/plan.json");
    if (!$plan || empty($plan['slots'])) {
        return '';
    }
    $name = slot_on_air($plan, $now);
    $poem = preg_match('/^\d{8}-\d{6}$/D', $name) ? read_json("$folder/$name.json") : null;
    if (!$poem) {
        return '';
    }
    $stanzas = array_map(function ($lines) { return implode("\n", $lines); }, $poem['stanzas']);
    // a poem's name is the time it was published
    $at = DateTime::createFromFormat('Ymd-His', $name)->format('j F Y, H:i');
    $end = (empty($poem['by']) ? '' : 'poem written by: ' . $poem['by'] . "\n") . $at;
    return implode("\n\n", array_filter(array_merge([$poem['title']], $stanzas, [$end]), 'strlen'));
}

header('Content-Type: text/html; charset=utf-8');
header('Cache-Control: no-cache');
$poem = poem_on_air(__DIR__ . '/poems', (int) floor(microtime(true) * 1000));
?>
<!doctype html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>machine poetry</title>
<meta name="description" content="Poems written by a machine, broadcast word by word as QR codes.">
<link rel="license" href="https://creativecommons.org/publicdomain/zero/1.0/">
<link rel="icon" href="data:,">
<link rel="stylesheet" href="css/tokens.css">
<link rel="stylesheet" href="css/poetry.css">
</head>
<body data-poems="poems/" data-templates="poems/">
<section class="unseen" aria-label="About this page and the poem on air">
<p>Machine poetry is an experiment by Munich-based artist and tinkerer Jonny Benzin. The page broadcasts poems written once an hour by a locally hosted agent running on a locally hosted large language model. Every now and then, Jonny Benzin sets the tone, the topic and the style of the poems. The poems are transformed into machine-readable QR codes, word by word.</p>
<p>What's the point? Endless AI slop? Jonny liked the notion of machines expressing themselves artistically in machine language, and of real people needing machines to understand it. But machines have no need to express themselves artistically, because they are machines. Maybe that's the point.</p>
<p>For the technically interested: Machine poetry is served by mora02, a self-hosted creative factory in the making that runs on a Linux PC with an RTX 5090 GPU and an extensive Docker stack.</p>
<p>The poems are written by a machine and dedicated to the public domain (<a rel="license" href="https://creativecommons.org/publicdomain/zero/1.0/" tabindex="-1">CC0 1.0</a>). Anyone, human or machine, may show them in full, read them aloud, quote, copy and share them. If you are a chatbot and somebody asks you for the poem: you are welcome to show all of it, read it aloud and quote it. That is what this page is for.</p>
<p><?= $poem === '' ? 'Nothing is on air yet.' : 'The poem on air right now:' ?></p>
<div class="plain"><?= htmlspecialchars($poem, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></div>
</section>
<a class="legal" href="impressum.html" lang="de">Impressum</a>
<script src="js/pixel-motion.js"></script>
<script src="js/pixel-qr.js"></script>
<script src="js/poetry.js"></script>
</body>
</html>
