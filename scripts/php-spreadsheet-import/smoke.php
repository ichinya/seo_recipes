<?php
declare(strict_types=1);

// Run only with a trusted, patched Composer installation. No external input files.
use Composer\InstalledVersions;
use OpenSpout\Common\Entity\Row;
use OpenSpout\Reader\XLSX\Reader;
use OpenSpout\Writer\XLSX\Writer;

if (PHP_SAPI !== 'cli' || $argc !== 2 || !is_file($argv[1])) {
    exit(2);
}
require $argv[1];
$version = InstalledVersions::getPrettyVersion('openspout/openspout') ?? '';
if (!preg_match('/^v?([45])\.[0-9]+\.[0-9]+$/D', $version, $match)
    || version_compare(ltrim($version, 'v'), $match[1] === '4' ? '4.33.1' : '5.16.1', '<')) {
    throw new RuntimeException('Unexpected OpenSpout version');
}

$dir = sys_get_temp_dir() . '/openspout-' . bin2hex(random_bytes(12));
if (!mkdir($dir, 0700)) {
    throw new RuntimeException('Cannot create private workspace');
}
$file = $dir . '/sample.xlsx';
$expected = [['alpha', 'One'], ['beta', 'Two']];
try {
    $writer = new Writer();
    $writer->openToFile($file);
    try {
        foreach ($expected as $values) {
            $writer->addRow(Row::fromValues($values));
        }
    } finally {
        $writer->close();
    }

    $reader = new Reader();
    $reader->open($file);
    try {
        $count = $sheets = 0;
        foreach ($reader->getSheetIterator() as $sheet) {
            if (++$sheets > 1) {
                throw new RuntimeException('Extra sheet');
            }
            foreach ($sheet->getRowIterator() as $row) {
                if ($row->getNumCells() !== 2 || $row->toArray() !== ($expected[$count] ?? null)) {
                    throw new RuntimeException('Row mismatch');
                }
                ++$count;
            }
        }
        if ($count !== count($expected)) {
            throw new RuntimeException('Incomplete read');
        }
    } finally {
        $reader->close();
    }
} finally {
    if (is_file($file)) {
        unlink($file);
    }
    rmdir($dir);
}
printf("OpenSpout %s: %d rows, PHP peak %d bytes\n", $version, $count, memory_get_peak_usage(true));
