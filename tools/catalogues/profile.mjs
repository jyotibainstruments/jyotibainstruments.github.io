#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../..', import.meta.url));
const isWin = process.platform === 'win32';
const venvPy = isWin
  ? `${root}/tools/catalogues/.venv/Scripts/python.exe`
  : `${root}/tools/catalogues/.venv/bin/python`;
const py = existsSync(venvPy) ? venvPy : (isWin ? 'py' : 'python3');
const args = existsSync(venvPy)
  ? [`${root}/tools/catalogues/profile.py`, ...process.argv.slice(2)]
  : isWin && py === 'py'
    ? ['-3', `${root}/tools/catalogues/profile.py`, ...process.argv.slice(2)]
    : [`${root}/tools/catalogues/profile.py`, ...process.argv.slice(2)];
const res = spawnSync(py, args, { stdio: 'inherit', cwd: root });
process.exit(res.status ?? 1);
