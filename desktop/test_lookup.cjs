// Run with node desktop/test_lookup.cjs from the repository root.
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync('app/src/main/assets/local.html','utf8');
const document={querySelector:s=>({})}, window={}, addEventListener=()=>{};
let attempts=0, prepared=0;
const pywebview={api:{fallback:async()=>{attempts++;return 'OK'}}};
const seed={title:'Test',artist:'Example',duration:200};
const run=new Function('document','window','addEventListener','pywebview','seed','assert','preparedOne','count',
html.split('<script>')[1].split('</script>')[0]+ `
return (async()=>{
  let license='https://creativecommons.org/publicdomain/zero/1.0/',downloads=0;
  get=async url=>{
    if(url.includes('advancedsearch'))return {json:async()=>({response:{docs:[{identifier:'test'}]}})};
    if(url.includes('metadata'))return {json:async()=>({
      metadata:{identifier:'test',creator:'Example',title:'Test',licenseurl:license,mediatype:'audio'},
      files:[{source:'original',name:'test.mp3',size:3,length:'200'}]})};
    downloads++;return new Response('abc');
  };
  assert.equal((await archive(seed)).size,3);
  license='unknown';
  assert.equal(await archive(seed),null);
  assert.equal(downloads,1);
  cache=async()=>null;
  library=async()=>null;
  await automatic(seed);
  assert.equal(count(),1);
  library=async()=>new Blob(['abc']);
  decode=async()=>({duration:200});
  prepare=async()=>preparedOne();
  await automatic(seed);
  assert.equal(count(),1);
  decode=async()=>({duration:100});
  await automatic(seed);
  assert.equal(count(),2);
  cache=async()=>new Blob(['saved']);
  await automatic(seed);
  assert.equal(count(),2);
})()`);
run(document,window,addEventListener,pywebview,seed,assert,()=>prepared++,()=>attempts)
.then(()=>{assert.equal(prepared,1);console.log('Lookup and Spotify fallback OK')})
.catch(e=>{console.error(e);process.exitCode=1});
