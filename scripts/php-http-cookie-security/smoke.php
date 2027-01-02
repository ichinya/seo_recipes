<?php
declare(strict_types=1);

// Only reviewed local source/autoloaders. No requests, responses or real cookies.
use Http\Message\Cookie;

const PACKAGE = 'php-http/message';
const SOURCE_COMMIT = '580b25e3f0f5485960264d903a2b850e7808b2b2';
const SOURCE_SHA256 = 'd19cc21bdf5cb92edf312b0a3d7505576ceaf8040d76dad2aafe69615bd82640';

if (PHP_SAPI !== 'cli' || $argc !== 3 || !in_array($argv[1], ['--source', '--autoload'], true)) {
    fwrite(STDERR, "Usage: smoke.php --source Cookie.php | --autoload vendor/autoload.php\n");
    exit(2);
}
$path = realpath($argv[2]);
if ($path === false || !is_file($path)) {
    fwrite(STDERR, "Expected a local regular file\n");
    exit(2);
}
if ($argv[1] === '--source') {
    // Exact standalone class from tag 1.17.0; preserve the upstream MIT LICENSE beside it.
    if (hash_file('sha256', $path) !== SOURCE_SHA256) {
        fwrite(STDERR, "Source does not match the reviewed 1.17.0 Cookie.php\n");
        exit(1);
    }
    $version = '1.17.0';
    $reference = SOURCE_COMMIT;
    require $path;
} else {
    require $path;
    if (!class_exists(\Composer\InstalledVersions::class)
        || !\Composer\InstalledVersions::isInstalled(PACKAGE)) {
        fwrite(STDERR, "Expected an installed Composer package\n");
        exit(1);
    }
    $version = \Composer\InstalledVersions::getPrettyVersion(PACKAGE) ?? '';
    $reference = \Composer\InstalledVersions::getReference(PACKAGE);
    if (!preg_match('/^v?1\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})$/D', $version)
        || version_compare(ltrim($version, 'v'), '1.17.0', '<') || !$reference) {
        fwrite(STDERR, "Expected a stable 1.x package at or above 1.17.0 with a reference\n");
        exit(1);
    }
}

$data = json_decode(file_get_contents(__DIR__ . '/fixtures.json'), true, 512, JSON_THROW_ON_ERROR);
$count = 0;
$check = static function ($actual, $expected, string $label) use (&$count): void {
    if ($actual !== $expected) {
        throw new RuntimeException('Failed: ' . $label);
    }
    ++$count;
};
$cookie = new Cookie($data['cookie']['name'], $data['cookie']['value'], null, $data['domain_attribute']);
foreach ($data['domain_cases'] as [$label, $hostname, $expected]) {
    $check($cookie->matchDomain($hostname), $expected, $label);
}
$check($cookie->getDomain(), 'shop.test', 'leading dot and case normalization');
$check($cookie->matchDomain("www.shop.test\n"), false, 'no match before final newline');
foreach (['', '.'] as $domain) {
    $check((new Cookie('fixture_session', 'synthetic-only', null, $domain))->matchDomain('shop.test'), false,
        'empty normalized domain does not match another host');
}
// Diagnostics document the class boundary; these are NOT host-only or PSL guarantees.
$check((new Cookie('fixture_session', 'synthetic-only'))->matchDomain('other.test'), true,
    'null domain has no bound origin');
$topLevel = new Cookie('fixture_session', 'synthetic-only', null, 'test');
$check($topLevel->isValid(), true, 'isValid does not validate domain scope');
$check($topLevel->matchDomain('shop.test'), true, 'class does not apply public suffix policy');
echo json_encode([
    'mode' => $argv[1] === '--source' ? 'pinned-standalone-class' : 'composer-autoloader',
    'package' => PACKAGE,
    'version' => $version,
    'reference' => $reference,
    'php_version' => PHP_VERSION,
    'sapi' => PHP_SAPI,
    'checks_passed' => $count,
    'http_requests_from_smoke' => 0,
    'cookie_jar_integration' => 'NOTRUN',
], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES) . PHP_EOL;
