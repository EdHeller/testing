// node xzcat.js <in.xz> <out>: unpacks an .xz file with the xz-decompress that the page uses (no xz program needed).
'use strict';
const fs = require('fs'), path = require('path');
const [, , input, output] = process.argv;
const file = [path.join(__dirname, 'xz-decompress.min.js'), path.join(__dirname, '..', 'xz-decompress.min.js'), path.join(__dirname, '..', '..', 'xz-decompress.min.js')].find(f => fs.existsSync(f));
if (!file || !input || !output) { console.error('usage: node xzcat.js in.xz out'); process.exit(2); }
const lib = require(file);
(async () => {
  const stream = new lib.XzReadableStream(new Response(fs.readFileSync(input)).body);
  fs.writeFileSync(output, Buffer.from(await new Response(stream).arrayBuffer()));
})().catch(e => { console.error('cannot unpack ' + input + ': ' + e.message); process.exit(1); });
