import {build} from 'esbuild';
import {copyFile, mkdir, rm} from 'node:fs/promises';
const outdir='web/generated';
await rm(outdir,{recursive:true,force:true});
await mkdir(outdir,{recursive:true});
await build({entryPoints:['ui/app.js'],outdir,loader:{'.tsv':'text'},bundle:true,splitting:true,format:'esm',target:'chrome110',minify:true,legalComments:'eof'});
for(const [family,part] of [['manrope','latin'],['manrope','cyrillic'],['jetbrains-mono','latin']]){
  await copyFile(`node_modules/@fontsource-variable/${family}/files/${family}-${part}-wght-normal.woff2`,`${outdir}/${family}-${part}.woff2`);
}
