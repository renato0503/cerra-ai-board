const fields=["name","aliases","description","instructions","starters","references_only"];
let library,templates,draftState;
const selectedPaths=()=>[...$("tree").querySelectorAll("input[data-path]:checked")].map(c=>c.dataset.path);
async function data(path,payload){return(await api(path,payload)).json();}
function notices(dialog,msg){$(dialog).querySelector("output").textContent=msg;}
function renderCalculations(node,results){
  if(Array.isArray(results)){
    if(!results.length)node.append(make("p","Nenhuma divergência confirmada nas verificações aplicáveis."));
    for(const row of results)node.append(make("h3",row.grade),make("p",row.label+" · "+row.difference),make("p",row.a.source+" / "+row.b.source),make("p",row.question));
  }else for(const [period,rows] of Object.entries(results)){
    node.append(make("h3",period));
    for(const r of rows){
      const details=make("details");
      const value=r.value===undefined?r.status:Number(r.value).toLocaleString("pt-BR",{maximumFractionDigits:2})+" "+r.unit;
      details.append(make("summary",r.label+" · "+(r.uncertain?"⚠️ ":"")+value+" "+(r.covenant||"")),make("p",r.formula));
      for(const f of Object.values(r.inputs))details.append(make("p",f.value+" · "+f.source));
      node.append(details);
    }
  }
}
async function round(){
  const id=key, scope=JSON.stringify(selectedPaths()),question=$("question").value.trim();
  const {personas}=await data("library");
  const mentions=[...question.matchAll(/@([\p{L}\p{N}_]+)/gu)].map(m=>m[1].toLocaleLowerCase());
  const ids=[];
  for(const alias of mentions){
    const hit=Object.keys(personas).find(k=>personas[k].aliases.some(a=>a.toLocaleLowerCase()===alias));
    if(!hit)throw Error("Persona desconhecida: @"+alias);
    if(!ids.includes(hit))ids.push(hit);
  }
  if(id!==key || scope!==JSON.stringify(selectedPaths()))return;
  if(!ids.length)return chat();
  const context=[];
  for(let i=0;i<ids.length;i++){
    const pid=ids[i];
    if(id!==key || scope!==JSON.stringify(selectedPaths()))return;
    if(ids.length>1)$("status").textContent=personas[pid].name+" respondendo ("+(i+1)+" de "+ids.length+")…";
    const result=await chat(pid,personas[pid].name,"",question);
    if(result===null){
      if(ids.length>1)$("status").textContent="Rodada interrompida em "+(i+1)+" de "+ids.length+".";
      return;
    }
    context.push(personas[pid].name+"\n"+result);
  }
  if(ids.length>1&&key===id)$("status").textContent="Rodada concluída ("+ids.length+" personas).";
  if(ids.length>1 && personas.nexialista && key===id){
    const button=make("button","Consolidar na Lente 5P™");
    button.onclick=action(async()=>{
      if(id!==key || scope!==JSON.stringify(selectedPaths()))throw Error("Restaure o escopo desta rodada.");
      await chat("nexialista","Consolidação na Lente 5P™",context.map(s=>s.slice(0,Math.floor(4200/context.length))).join("\n"),question);
    });$("messages").append(button);
  }
}
async function getLibrary(selected){
  library=await data("library");
  $("person").replaceChildren(...Object.entries(library.personas).map(([k,p])=>new Option(p.name,k)));
  if(selected && library.personas[selected])$("person").value=selected;
  $("strict").checked=library.strict;$("capture").disabled=$("updateLinks").disabled=library.strict;
  $("networkLog").textContent=(await data("library/access")).map(e=>e.data+" · "+e.url+" · "+e.resultado).join("\n");
  edit();
}
function edit(blank=false){
  const p=(!blank && library.personas[$("person").value])||{};
  $("pname").value=p.name||"";$("aliases").value=(p.aliases||[]).join(" ");
  $("description").value=p.description||"";$("instructions").value=p.instructions||"";
  $("starters").value=(p.starters||[]).join("\n");$("refsOnly").checked=!!p.references_only;
  $("references").replaceChildren(...(p.refs||[]).map(r=>make("p",r.name+" · "+r.date+" "+r.url)));
  $("url").value="";$("deletePerson").disabled=!p.name;
}
$("library").onclick=action(async()=>{await getLibrary();$("editor").showModal();});
$("person").onchange=()=>edit();$("newPerson").onclick=()=>{$("person").selectedIndex=-1;edit(true);};
$("savePerson").onclick=action(async()=>{
  const p={name:$("pname").value,aliases:$("aliases").value.trim().split(/\s+/),description:$("description").value,instructions:$("instructions").value,
    starters:$("starters").value.split("\n").filter(Boolean),references_only:$("refsOnly").checked};
  const r=await data("library/save?id="+$("person").value,p);await getLibrary(r.id);notices("editor","Persona salva");
});
$("deletePerson").onclick=action(async()=>{if(confirm("Excluir esta persona da biblioteca?")){await api("library/delete?id="+$("person").value,{});await getLibrary();}});
$("strict").onchange=action(async()=>{await api("library/strict?enabled="+$("strict").checked,{});await getLibrary($("person").value);});
async function capture(payload){
  const id=$("person").value;if(!id)throw Error("Salve a persona antes de adicionar referências.");
  const result=await data("library/reference?id="+id,payload);
  notices("editor","Referência salva · "+(result.final||result.name));await getLibrary(id);
}
$("capture").onclick=action(()=>capture({url:$("url").value}));
$("updateLinks").onclick=action(async()=>{for(const r of library.personas[$("person").value].refs.filter(r=>r.url))await capture({ref:r.id});});
$("refFile").onchange=action(async()=>{
  const file=$("refFile").files[0];if(!file)return;
  if(file.size>8*1024*1024)throw Error("Limite de 8 MiB por referência");
  const encoded=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result.split(",")[1]);r.onerror=reject;r.readAsDataURL(file);});
  await capture({name:file.name,content:encoded});$("refFile").value="";
});
for(const b of document.querySelectorAll(".close"))b.onclick=()=>b.closest("dialog").close();
function resetDraft(){draftState=null;$("draft").replaceChildren();$("export").disabled=true;
  $("format").replaceChildren(...templates[$("template").value].formats.map(f=>new Option(f,f)));}
async function loadOutputs(){
  const box=$("savedOutputs");box.replaceChildren();
  if(!key)return;
  const {outputs}=await data(key+"/outputs");
  if(!outputs.length){box.append(make("p","Nenhum entregável salvo neste cofre."));return;}
  for(const item of outputs){
    const row=make("p",item.template+" ("+item.format.toUpperCase()+") · "+item.modified+" · "+item.file+" ");
    const openBtn=make("button","Abrir");openBtn.type="button";openBtn.className="badge";
    openBtn.onclick=action(()=>api(key+"/outputs/open",{file:item.file}));
    const delBtn=make("button","Excluir");delBtn.type="button";delBtn.className="badge";
    delBtn.onclick=action(async()=>{if(confirm("Excluir "+item.file+"?")){await api(key+"/outputs/delete",{file:item.file});await loadOutputs();notices("report","Entregável excluído.");}});
    row.append(openBtn," ",delBtn);box.append(row);
  }
}
$("reports").onclick=action(async()=>{if(!key)throw Error("Selecione um cofre.");templates=await data("templates");
  $("template").replaceChildren(...Object.entries(templates).map(([id,t])=>new Option(t.name,id)));resetDraft();await loadOutputs();$("report").showModal();});
$("template").onchange=resetDraft;
$("preview").onclick=action(async()=>{
  const id=key,template=$("template").value;resetDraft();notices("report","Preparando prévia…");
  const result=await data(id+"/draft",{template,paths:selectedPaths(),model:$("model").value,question:$("question").value||templates[template].name});
  if(key!==id||template!==$("template").value)return;
  draftState={id,key,template,result};
  for(const item of result.content.items){
    const input=make("textarea");input.value=item.text;input.maxLength=1600;
    input.oninput=()=>item.text=input.value;
    const src=result.sources[item.source-1];
    $("draft").append(make("h3",item.section),input,make("small",src.path+" • "+src.marker));
  }
  for(const row of result.calculated)$("draft").append(make("p",row.join(" · ")));
  $("export").disabled=false;notices("report","Revise o conteúdo antes de exportar.");
});
$("export").onclick=action(async()=>{
  if(!draftState||draftState.key!==key)throw Error("Gere uma prévia neste cofre.");
  const r=await data(key+"/export",{draft:draftState.result.id,content:draftState.result.content,format:$("format").value});
  await loadOutputs();
  notices("report","Salvo em .cerra/outputs/"+r.file);
});
async function pickLocalFolder(){
  if(window.pywebview?.api?.folder){
    try{
      return (await window.pywebview.api.folder()) || "";
    }catch(_err){
      // fallback to native OS picker via local backend
    }
  }
  const result=await data("pick-folder",{});
  return result.path||"";
}
$("folder").onclick=action(async()=>{
  $("status").textContent="Abrindo seletor de pastas…";
  const path=await pickLocalFolder();
  if(path){
    $("path").value=path;
    $("status").textContent="Pasta selecionada: "+path+" — clique em Vincular pasta.";
  }else{
    $("status").textContent="Seleção de pasta cancelada.";
  }
});

