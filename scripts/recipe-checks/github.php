<?php
declare(strict_types=1);

use Github\Client;
use GuzzleHttp\Handler\MockHandler;
use GuzzleHttp\HandlerStack;
use GuzzleHttp\Middleware;
use GuzzleHttp\Psr7\Response;

require __DIR__.'/vendor/autoload.php';

$history = [];
$stack = HandlerStack::create(new MockHandler([
    new Response(200, ['Content-Type' => 'application/json'], '{"name":"recipes"}'),
]));
$stack->push(Middleware::history($history));
$api = Client::createWithHttpClient(new GuzzleHttp\Client(['handler' => $stack]));
$read = static function (string $method, string $owner, string $repo) use ($api): ?array {
    if ([$method, $owner, $repo] !== ['GET', 'demo', 'recipes']) {
        return null;
    }
    return $api->repo()->show($owner, $repo);
};
foreach ([['POST','demo','recipes'], ['GET','other','recipes'], ['GET','demo','private']] as $args) {
    if ($read(...$args) !== null || $history) {
        throw new RuntimeException('Request outside application policy');
    }
}
if ($read('GET', 'demo', 'recipes')['name'] !== 'recipes' || count($history) !== 1) {
    throw new RuntimeException('Unexpected request count or response');
}
$request = $history[0]['request'];
if ($request->getMethod() !== 'GET' || (string)$request->getUri() !== 'https://api.github.com/repos/demo/recipes'
    || $request->hasHeader('Authorization')) {
    throw new RuntimeException('Unexpected request shape');
}
echo json_encode([
    'package' => Composer\InstalledVersions::getPrettyVersion('knplabs/github-api'),
    'transport' => Composer\InstalledVersions::getPrettyVersion('guzzlehttp/guzzle'),
    'mockCalls' => count($history), 'rejected' => 3,
], JSON_THROW_ON_ERROR), PHP_EOL;
