#!/usr/bin/env node
// "mdbook test" for C and C++: builds and runs the code blocks of a book with the same clang + lld + WASI runtime that the page uses.
//
//   node mdbook-c-test.js <book folder | folder with .md files | file.md ...>        (from the command line)
//   [output.c-test]                                                                 (as a renderer: "mdbook build" runs it and fails when a block fails)
//   command = "node /path/to/wasm-clang/mdbook-c-test.js"
//
// Blocks are fenced code with c, cpp, c++, cc or cxx as the language. As for Rust in mdBook:
//   ignore                 not tested               no_run          built, not run            should_panic   must exit with a non-zero code or trap
//   compile_fail           the compiler must reject it             editable, noplayground    only matter for the page
// Hidden lines ("//~ ") are part of the program; settings ("//@ args: ...", "stdin:", "env:", "file:", "expect:", "exit:") say how to run it
// and what it must print (see wasm-clang-embed.js). Extra words in the fence: exceptions (C++ throw/catch), std=c++17, O0/O1/O2/O3.
// Needs node 24+ (run with --experimental-wasm-exnref when the node version still wants it).
'use strict';
const fs = require('fs'), path = require('path');
const {parseSource} = require('./wasm-clang-embed.js');
function loadToolchain() {
  for (const p of ['./toolchain.js', '../tests/wasi/toolchain.js']) { try { return require(p); } catch (e) { if (e.code !== 'MODULE_NOT_FOUND') throw e; } }
  throw new Error('toolchain.js not found next to this script or in ../tests/wasi');
}
const LANGS = {c: 'c', cpp: 'c++', 'c++': 'c++', cc: 'c++', cxx: 'c++'};

// {{#include file}} and {{#include file:from:to}} (mdBook expands these before it renders; the renderer mode gets the text already expanded)
function expandIncludes(text, dir, depth = 0) {
  return text.replace(/\{\{#include\s+([^}\s]+?)\s*\}\}/g, (all, spec) => {
    if (depth > 8) return all;
    const [file, from, to] = spec.split(':');
    let body;
    try { body = fs.readFileSync(path.resolve(dir, file), 'utf8'); } catch (e) { return all; }
    if (from !== undefined || to !== undefined) {
      const lines = body.split('\n');
      body = lines.slice(from ? Math.max(0, +from - 1) : 0, to ? +to : undefined).join('\n');
    }
    return expandIncludes(body, path.dirname(path.resolve(dir, file)), depth + 1);
  });
}

// the fenced blocks of a Markdown text: [{lang, attrs, text, line}]
function blocksOf(markdown) {
  const out = [];
  const lines = markdown.split('\n');
  for (let i = 0; i < lines.length; ++i) {
    const m = /^(\s{0,3})(`{3,}|~{3,})\s*([^`]*)$/.exec(lines[i]);
    if (!m) continue;
    const fence = m[2], info = m[3].trim();
    const body = [];
    let j = i + 1;
    for (; j < lines.length; ++j) {
      const close = /^\s{0,3}(`{3,}|~{3,})\s*$/.exec(lines[j]);
      if (close && close[1][0] === fence[0] && close[1].length >= fence.length) break;
      body.push(lines[j].replace(new RegExp('^\\s{0,' + m[1].length + '}'), ''));
    }
    const words = info.split(/[\s,]+/).filter(Boolean);
    if (words.length && LANGS[words[0].toLowerCase()]) out.push({lang: LANGS[words[0].toLowerCase()], attrs: words.slice(1), text: body.join('\n'), line: i + 1});
    i = j;
  }
  return out;
}

async function testBlocks(items, tc, opts = {}) {
  let pass = 0, fail = 0, skipped = 0;
  const log = opts.log || console.log;
  for (const b of items) {
    const where = `${b.file}:${b.line}`;
    if (b.attrs.includes('ignore')) { ++skipped; log(`skip ${where} (ignore)`); continue; }
    if (opts.filter && !where.includes(opts.filter)) continue;
    const p = parseSource(b.text);
    const std = (b.attrs.find(a => /^std=/.test(a)) || '').slice(4) || (b.lang === 'c' ? 'gnu17' : 'c++20');
    const o = (b.attrs.find(a => /^O[0-3sz]$/.test(a)) || 'O1').slice(1);
    const exceptions = b.lang === 'c++' && (b.attrs.includes('exceptions') || /\b(throw|catch)\b/.test(p.program)) ? 'exnref' : false;
    const built = await tc.build(p.program, {lang: b.lang, opt: o, std, exceptions});
    const problems = [];
    const errors = () => built.log.split('\n').filter(l => /error|warning: /.test(l) && !l.startsWith('>')).slice(0, 6).join('\n    ');
    if (b.attrs.includes('compile_fail')) {
      if (built.wasm) problems.push('it was expected not to compile, but it did');
    } else if (!built.wasm) {
      problems.push('does not build:\n    ' + errors());
    } else if (!b.attrs.includes('no_run')) {
      const r = await tc.run(built.wasm, {args: p.args, env: p.env, stdin: p.stdin || '', files: p.files, timeout: opts.timeout || 20000});
      const out = r.stdout.toString('utf8');
      if (b.attrs.includes('should_panic')) {
        if (r.exit === 0) problems.push('it was expected to fail (exit code or trap), but exited with 0');
      } else {
        if (r.exit !== p.exit) problems.push(`exit code ${r.exit === null ? 'trap: ' + (r.trap || '').split('\n')[0] : r.exit}, expected ${p.exit}`);
        if (p.expect !== null && out !== p.expect && out !== p.expect + '\n') problems.push(`output differs\n    expected: ${JSON.stringify(p.expect)}\n    got:      ${JSON.stringify(out)}`);
      }
    }
    if (problems.length) { ++fail; log(`FAIL ${where} (${b.lang})\n  ${problems.join('\n  ')}`); } else { ++pass; log(`ok   ${where} (${b.lang}${b.attrs.length ? ', ' + b.attrs.join(',') : ''})`); }
  }
  log(`\n${pass} passed, ${fail} failed, ${skipped} ignored`);
  return fail;
}

function collectFiles(args) {
  const files = [];
  const walk = p => {
    const st = fs.statSync(p);
    if (st.isDirectory()) { for (const e of fs.readdirSync(p).sort()) { if (e !== 'node_modules' && e !== 'book' && !e.startsWith('.')) walk(path.join(p, e)); } }
    else if (/\.md$/i.test(p)) files.push(p);
  };
  for (const a of args) walk(fs.existsSync(path.join(a, 'src')) && fs.statSync(a).isDirectory() ? path.join(a, 'src') : a);
  return files;
}

async function main() {
  const argv = process.argv.slice(2);
  const {Toolchain} = loadToolchain();
  const filterIdx = argv.indexOf('--filter');
  const filter = filterIdx >= 0 ? argv.splice(filterIdx, 2)[1] : undefined;
  let items = [];
  if (argv.length === 0 && !process.stdin.isTTY) {
    // run as an mdBook renderer: the book arrives as JSON on standard input
    let json = '';
    for await (const chunk of process.stdin) json += chunk;
    const ctx = JSON.parse(json);
    const walk = list => { for (const it of list) { const ch = it.Chapter || it.chapter; if (!ch) continue; if (ch.content) for (const b of blocksOf(ch.content)) items.push({...b, file: ch.source_path || ch.path || ch.name}); walk(ch.sub_items || []); } };
    walk(ctx.book.items || ctx.book.sections || []);
  } else {
    if (argv.length === 0) { console.error('usage: mdbook-c-test.js <book folder | .md files...> [--filter text]'); process.exit(2); }
    for (const f of collectFiles(argv)) {
      for (const b of blocksOf(expandIncludes(fs.readFileSync(f, 'utf8'), path.dirname(f)))) items.push({...b, file: path.relative(process.cwd(), f)});
    }
  }
  if (!items.length) { console.log('no C or C++ code blocks'); return 0; }
  const tc = await Toolchain.create();
  return testBlocks(items, tc, {filter});
}
if (require.main === module) main().then(n => process.exit(n ? 1 : 0), e => { console.error(e); process.exit(2); });
module.exports = {blocksOf, expandIncludes, testBlocks};
