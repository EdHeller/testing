// Runs many jobs on a pool of worker threads, each with its own toolchain (clang, lld, file system). A job that takes too long (a program in an
// endless loop cannot be interrupted from inside its thread) gets its worker killed and replaced.
//   const results = await runPool({handler: require.resolve('./c_torture_handler.js'), jobs: [...], workers: 4, timeoutMs: 120000, onResult(r){...}});
'use strict';
const {Worker, isMainThread, parentPort, workerData} = require('worker_threads');
const path = require('path');

if (isMainThread) {
  const {loadAssets} = require('./toolchain.js');
  module.exports.runPool = async function runPool({handler, jobs, workers = 4, timeoutMs = 120000, onResult = () => {}, assets = null, init = {}}) {
    assets = assets || loadAssets();
    const results = new Array(jobs.length);
    let next = 0, done = 0;
    return new Promise(resolve => {
      const start = () => {
        const w = new Worker(__filename, {workerData: {handler, assets, init}, resourceLimits: {maxOldGenerationSizeMb: 4096, stackSizeMb: 16}});
        let current = -1, timer = null, alive = true;
        const give = () => {
          if (next >= jobs.length) { alive = false; w.terminate(); if (done === jobs.length) resolve(results); return; }
          current = next++;
          w.postMessage({index: current, job: jobs[current]});
          timer = setTimeout(() => finish({status: 'timeout', detail: `no result after ${timeoutMs} ms`}, true), timeoutMs);
        };
        const finish = (res, kill) => {
          clearTimeout(timer);
          const i = current; current = -1;
          results[i] = {job: jobs[i], ...res};
          ++done;
          onResult(results[i], i);
          if (kill) { alive = false; w.terminate(); if (done === jobs.length) return resolve(results); if (next < jobs.length) start(); }
          else give();
        };
        w.on('message', m => { if (m.ready) give(); else if (m.index === current) finish(m.result, false); });
        w.on('error', e => { if (alive && current >= 0) finish({status: 'crash', detail: String(e && e.stack || e)}, true); });
        w.on('exit', () => { if (alive && current >= 0) finish({status: 'crash', detail: 'worker exited'}, true); });
      };
      for (let i = 0; i < Math.min(workers, jobs.length); ++i) start();
      if (jobs.length === 0) resolve(results);
    });
  };
} else {
  (async () => {
    const {Toolchain} = require('./toolchain.js');
    const handler = require(workerData.handler);
    const tc = await Toolchain.create(workerData.assets);
    if (handler.init) await handler.init(tc, workerData.init);
    parentPort.on('message', async ({index, job}) => {
      let result;
      try { result = await handler.handle(job, tc); } catch (e) { result = {status: 'crash', detail: String(e && e.stack || e)}; }
      parentPort.postMessage({index, result});
    });
    parentPort.postMessage({ready: true});
  })();
}
