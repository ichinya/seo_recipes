// cheerio-select 2 and css-select 5 still read node predicates from domutils.
// Remove this bridge when Cheerio supports domutils 4 natively. Keep domhandler aligned with Cheerio.
export * from 'domutils-core';
export { isTag, isCDATA, isText, isComment, isDocument, hasChildren } from 'domhandler';
