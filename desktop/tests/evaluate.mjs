import {readFileSync} from 'node:fs';
import {evaluate} from '../web/js/evaluate.mjs';
if(!process.argv[2])throw Error('请传入评测 JSON 文件，可一次传入多场');
console.log(JSON.stringify(evaluate(process.argv.slice(2).map(f=>JSON.parse(readFileSync(f,'utf8').replace(/^\uFEFF/,'')))),null,2));
