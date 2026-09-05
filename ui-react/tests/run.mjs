import { build } from 'esbuild';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
const dir = await mkdtemp(join(tmpdir(), 'rnd-ui-tests-'));
try {
  await build({entryPoints:['tests/contracts.test.ts'],bundle:true,platform:'node',format:'esm',outfile:join(dir,'tests.mjs'),alias:{'@':new URL('../src',import.meta.url).pathname},define:{'import.meta.env':'{}'},banner:{js:'globalThis.window = {__RND_CONFIG__: {}};'},packages:'bundle'});
  const result = spawnSync(process.execPath,[join(dir,'tests.mjs')],{stdio:'inherit'});
  process.exitCode = result.status ?? 1;
} finally {await rm(dir,{recursive:true,force:true});}
