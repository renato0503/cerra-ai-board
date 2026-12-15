const $ = id => document.getElementById(id);
const make = (tag, text) => Object.assign(document.createElement(tag), {textContent:text ?? ""});
let key = "", activeSource, activeChat, activeChatId = "";
let pagePreviewUrl = "";
const previous = new Map();
function clearPagePreview(){
  if(pagePreviewUrl) URL.revokeObjectURL(pagePreviewUrl);
  pagePreviewUrl="";
  $("previewImage").removeAttribute("src");
}
$("sourcePreview").addEventListener("close",clearPagePreview);
async function api(path, data, signal) {
  const options=data===undefined?{}:{
    method:"POST",headers:{"Content-Type":"application/json","X-Cerra":"local"},body:JSON.stringify(data)
  };
  if(signal)options.signal=signal;
  const response = await fetch("/api/"+path, options);
  if (!response.ok) throw Error((await response.json()).detail || response.statusText);
  return response;
}
function action(fn) {
  return async event => {
    event?.preventDefault();
    $("status").textContent="";
    try { await fn(); } catch (error) { $("status").textContent=error.message; const out=document.querySelector("dialog[open] output");if(out)out.textContent=error.message; }
  };
}
async function models(){
  const result=await (await api("models")).json();
  $("health").textContent=result.status;
  const ready=result.models.some(m=>m.capabilities.includes("completion"));
  $("healthDot")?.classList.toggle("is-warn",!ready);
  $("model").replaceChildren(...result.models.filter(m=>m.capabilities.includes("completion")).map(m=>new Option(m.name,m.name)));
}
async function cancelActiveChat(chat=activeChat){
  if(!chat)return true;
  try{
    const result=await(await api(chat.vaultId+"/chat/"+chat.requestId+"/cancel",{})).json();
    $("status").textContent=result.cancelled?"Cancelamento solicitado.":"A resposta já foi encerrada.";
    return true;
  }catch(error){
    $("status").textContent="Não foi possível cancelar a geração: "+error.message;
    return false;
  }
}
async function loadChats(selectedId=""){
  const id=key;
  const sel=$("chatList");sel.replaceChildren();
  if(!id){activeChatId="";$("renameChat").disabled=$("deleteChat").disabled=true;return;}
  const {chats}=await(await api(id+"/chats")).json();
  if(id!==key)return;
  sel.append(new Option("(Nova conversa)",""));
  for(const c of chats)sel.append(new Option(c.title+" ("+c.message_count+")",c.id));
  if(selectedId && chats.some(c=>c.id===selectedId)){
    sel.value=selectedId;activeChatId=selectedId;
  }else if(!selectedId && activeChatId && chats.some(c=>c.id===activeChatId)){
    sel.value=activeChatId;
  }else{
    sel.value="";activeChatId="";
  }
  $("renameChat").disabled=$("deleteChat").disabled=!activeChatId;
}
async function openChat(chatId){
  const id=key;
  activeChatId=chatId||"";
  $("renameChat").disabled=$("deleteChat").disabled=!activeChatId;
  $("messages").replaceChildren();
  if(!id||!activeChatId)return;
  const record=await(await api(id+"/chats/"+activeChatId)).json();
  if(id!==key||activeChatId!==record.id)return;
  for(const msg of record.messages||[]){
    const box=make("section"),mode=make("small"),body=make("p");
    box.append(make("h2",msg.persona_name||msg.question),mode,body);
    let modeText=msg.mode||"";
    const sources=msg.sources||[];
    if(sources.some(s=>s.marker.includes("OCR")||s.text.includes("⚠️")))
      modeText+=" · ⚠️ Há leitura por OCR no escopo. Confira os números no original.";
    if(msg.cancelled)modeText+=" · Resposta interrompida";
    mode.textContent=modeText;
    if(msg.calculated){
      const details=make("details");details.open=true;
      details.append(make("summary","Resultados e memória de cálculo"));
      renderCalculations(details,msg.calculated);box.append(details);
    }
    answer(body,msg.text||"",sources);
    $("messages").append(box);
  }
}
async function switchVault(){
  const previousChat=activeChat;
  const cancelled=previousChat?await cancelActiveChat(previousChat):true;
  if(previousChat&&cancelled)previousChat.controller.abort();
  key=$("vault").value;
  activeSource=null;activeChatId="";
  $("previewPage").hidden=true;
  if($("sourcePreview").open) $("sourcePreview").close();
  else clearPagePreview();
  $("messages").replaceChildren(); $("tree").replaceChildren(); $("original").hidden=true;
  $("sourceTitle").textContent=""; $("excerpt").textContent="Selecione uma citação na resposta.";
  if(key){
    await refresh(true);
    await loadChats();
    if($("chatList").options.length>1){
      const latest=$("chatList").options[1].value;
      $("chatList").value=latest;
      await openChat(latest);
    }
  }else{
    await loadChats();
  }
  if(previousChat&&!cancelled)$("status").textContent="Aviso: não foi possível confirmar o cancelamento da resposta anterior.";
}
async function vaults(selected){
  const items=await (await api("vaults")).json();
  $("vault").replaceChildren(...Object.entries(items).map(([id,path])=>new Option(path,id)));
  if(selected) $("vault").value=selected;
  await switchVault();
}
async function refresh(sync, retryFailed=false){
  if(!key) throw Error("Vincule uma pasta primeiro.");
  const id=key;
  const selected=new Map([...$("tree").querySelectorAll("input[data-path]")].map(c=>[c.dataset.path,c.checked]));
  $("status").textContent=sync?(retryFailed?"Tentando novamente arquivos com falha…":"Lendo documentos locais…"):"";
  if(sync){
    $("cancelSync").hidden=false;$("sync").disabled=true;$("retrySync").hidden=true;
    $("syncProgressTrack").hidden=false;$("syncProgressFill").classList.add("indeterminate");
  }
  let progressTimer, polling=true;
  const pollProgress=async()=>{
    try{
      const progress=await (await api(id+"/sync-status")).json();
      if(!polling||id!==key)return;
      if(progress.state==="running"){
        const count=progress.total?progress.processed+"/"+progress.total:String(progress.processed);
        const pageInfo=progress.pages>1?" (pág. "+progress.page+"/"+progress.pages+")":"";
        const current=progress.current?" · "+progress.current+pageInfo:"";
        const failed=progress.failed?" · falha neste arquivo":"";
        $("status").textContent="Documentos: "+count+current+failed;
      }
      if(progress.state==="running"||progress.state==="idle"){
        progressTimer=setTimeout(pollProgress,200);
      }
    }catch(error){
      if(polling&&id===key)$("status").textContent="Progresso indisponível: "+error.message;
    }
  };
  if(sync)progressTimer=setTimeout(pollProgress,150);
  let result;
  try{
    const endpoint=sync?id+"/sync"+(retryFailed?"?retry_failed=true":""):id+"/files/meta";
    result=await (await api(endpoint,sync?{}:undefined)).json();
  }finally{
    polling=false;
    clearTimeout(progressTimer);
    if(sync){
      $("cancelSync").hidden=true;$("sync").disabled=false;
      $("syncProgressTrack").hidden=true;$("syncProgressFill").classList.remove("indeterminate");
    }
  }
  const meta=sync?(result.meta||Object.fromEntries(Object.entries(result.files||{}).map(([p,e])=>[p,{error:e,ocr_pages:0,has_warning:false}]))):result;
  if(id!==key) return;
  const tree=$("tree"); tree.replaceChildren();
  const folders=new Map([["",tree]]);
  let hasErrors=false;
  for(const [path,info] of Object.entries(meta)){
    const error=typeof info==="string"?info:(info.error||"");
    const ocrPages=typeof info==="object"?(info.ocr_pages||0):0;
    const hasWarning=typeof info==="object"&&Boolean(info.has_warning);
    if(error)hasErrors=true;
    const parts=path.split("/"); let prefix="",parent=tree;
    for(const part of parts.slice(0,-1)){
      prefix+=part+"/";
      if(!folders.has(prefix)){
        const folder=make("details"); folder.open=true;
        const summary=make("summary"), toggle=make("input");
        toggle.type="checkbox";toggle.checked=true;toggle.setAttribute("aria-label","Selecionar "+prefix);
        toggle.onchange=()=>{for(const child of folder.querySelectorAll("input:not(:disabled)")) child.checked=toggle.checked;};
        summary.append(toggle,document.createTextNode(part));folder.append(summary);parent.append(folder);folders.set(prefix,folder);
      }
      parent=folders.get(prefix);
    }
    const label=make("label"), box=make("input");
    box.type="checkbox"; box.dataset.path=path; box.checked=!error && (selected.get(path)??true); box.disabled=!!error;
    let suffix="";
    if(error)suffix=" · "+error;
    else{
      if(ocrPages>0)suffix+=" · 📷 OCR";
      if(hasWarning)suffix+=" · ⚠️";
    }
    const reprocess=make("button","↻");reprocess.type="button";reprocess.title="Reprocessar "+parts.at(-1);reprocess.className="badge";
    reprocess.onclick=action(async()=>{
      $("status").textContent="Reprocessando "+path+"…";
      const res=await(await api(id+"/sync/file",{path})).json();
      await refresh(false);
      $("status").textContent=res.summary;
    });
    label.append(box,document.createTextNode(parts.at(-1)+suffix+" "),reprocess);parent.append(label);
  }
  $("retrySync").hidden=!hasErrors;
  $("status").textContent=result.summary ?? Object.keys(meta).length+" documentos na pasta";
}
function answer(node,text,sources){
  node.replaceChildren();
  for(const piece of text.split(/(\[F\d+(?::L\d+)?\])/g)){
    const hit=piece.match(/^\[F(\d+)(?::L(\d+))?\]$/);
    let source=hit && sources[Number(hit[1])-1];
    if(source && hit[2]){
      const row=source.text.split("\n").find(line=>line.includes("| L. "+hit[2]+"]"));
      source=row?{...source,text:row,marker:source.marker+" | L. "+hit[2]}:null;
    }
    if(!source){node.append(document.createTextNode(piece));continue;}
    const badge=make("button",(source.kind==="reference"?"📚 ":"📄 ")+source.path+" • "+source.marker);badge.className="badge";
    badge.onclick=()=>{
      activeSource={path:source.path,page:Number(source.marker.match(/^p\.\s*(\d+)/i)?.[1])||0,excerpt:source.text};
      $("sourceTitle").textContent=source.path+" • "+source.marker;
      $("excerpt").textContent=source.text;
      $("original").hidden=source.kind==="reference";
      $("previewPage").hidden=source.kind==="reference"||!activeSource.page||!/\.(pdf|png|jpe?g|tiff?|bmp)$/i.test(source.path);
    };
    node.append(badge);
  }
}
async function chat(persona="",name="",perspectives="",question=$("question").value.trim()){
  const id=key;
  const paths=[...$("tree").querySelectorAll("input[data-path]:checked")].map(c=>c.dataset.path);
  if(!id || !$("model").value) throw Error("Selecione um cofre e um modelo local.");
  if(activeChat) throw Error("Já existe uma resposta em andamento.");
  if(!activeChatId){
    const created=await(await api(id+"/chats",{title:question})).json();
    if(key!==id)return null;
    activeChatId=created.id;
  }
  const chatId=activeChatId;
  const thread=JSON.stringify([id,chatId,paths,persona]);
  const earlier_questions=previous.get(thread) || [];
  const requestId=crypto.randomUUID(),controller=new AbortController();
  const current={vaultId:id,requestId,controller};
  activeChat=current;$("cancelChat").hidden=false;
  let box,mode,body,text="",sources=[],cancelled=false;
  try{
    const response=await api(id+"/chat",{
      request_id:requestId,chat_id:chatId,question,paths,model:$("model").value,earlier_questions,persona,perspectives,
      tolerance:Number($("tolerance").value)/100,materiality:Number($("materiality").value)/100
    },controller.signal);
    if(key!==id){await response.body.cancel();return null;}
    box=make("section");mode=make("small");body=make("p");
    box.append(make("h2",name||question),mode,body);$("messages").append(box);
    let pending="";
    const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
    try{
      while(true){
        const {value,done}=await reader.read();
        if(key!==id){await reader.cancel();cancelled=true;break;}
        if(done) break;
        pending+=value;
        const lines=pending.split("\n");pending=lines.pop();
        for(const line of lines){
          const event=JSON.parse(line);
          if(event.error)throw Error(event.error);
          if(event.cancelled){
            cancelled=true;mode.textContent+=" · Resposta interrompida";break;
          }
          if(event.calculated){
            const details=make("details");details.open=true;
            details.append(make("summary","Resultados e memória de cálculo"));
            renderCalculations(details,event.calculated);box.append(details);
          }
          if(event.sources){
            sources=event.sources;mode.textContent=event.mode;
            if(sources.some(s=>s.marker.includes("OCR") || s.text.includes("⚠️")))
              mode.textContent+=" · ⚠️ Há leitura por OCR no escopo. Confira os números no original.";
          }
          if(event.token){text+=event.token;answer(body,text,sources);$("messages").scrollTop=$("messages").scrollHeight;}
        }
        if(cancelled)break;
      }
    }catch(error){
      if(controller.signal.aborted){cancelled=true;}
      else{
        if(text&&mode)mode.textContent+=" · Resposta interrompida";
        throw error;
      }
    }
    if(key===id&&!cancelled)previous.set(thread,[...earlier_questions,question].slice(-4));
    if(key===id&&!cancelled&&sources.length&&!body.querySelector(".badge")){
      const note=make("details"),links=make("p");
      note.append(make("summary","Resposta sem citação explícita · conferir trechos consultados"),links);
      answer(links,sources.map((_,i)=>"[F"+(i+1)+"]").join(" "),sources);box.append(note);
    }
    if(cancelled&&!text&&box)box.remove();
    if(key===id)await loadChats(chatId);
    return cancelled?null:text;
  }catch(error){
    if(controller.signal.aborted)return null;
    throw error;
  }finally{
    if(activeChat===current){activeChat=null;$("cancelChat").hidden=true;}
  }
}
$("register").onsubmit=action(async()=>{const result=await (await api("vaults",{path:$("path").value})).json();await vaults(result.id);});
$("vault").onchange=action(switchVault);$("sync").onclick=action(()=>refresh(true));
$("chatList").onchange=action(()=>openChat($("chatList").value));
$("newChat").onclick=action(async()=>{if(!key)return;activeChatId="";$("chatList").value="";$("messages").replaceChildren();$("renameChat").disabled=$("deleteChat").disabled=true;$("question").focus();});
$("renameChat").onclick=action(async()=>{
  if(!key||!activeChatId)return;
  const title=prompt("Novo título da conversa:");
  if(!title||!title.trim())return;
  await api(key+"/chats/"+activeChatId+"/rename",{title:title.trim()});
  await loadChats(activeChatId);
});
$("deleteChat").onclick=action(async()=>{
  if(!key||!activeChatId)return;
  if(!confirm("Excluir esta conversa do cofre?"))return;
  await api(key+"/chats/"+activeChatId+"/delete",{});
  activeChatId="";$("messages").replaceChildren();
  await loadChats();
});
$("cancelSync").onclick=action(async()=>{if(!key)return;const r=await(await api(key+"/sync/cancel",{})).json();$("status").textContent=r.cancelled?"Cancelando atualização…":"Nenhuma atualização em andamento.";});
$("retrySync").onclick=action(()=>refresh(true,true));
$("cancelChat").onclick=action(()=>cancelActiveChat());
$("original").onclick=action(()=>{if(!activeSource)throw Error("Selecione uma fonte.");return api(key+"/open",{path:activeSource.path});});
$("previewPage").onclick=action(async()=>{
  if(!activeSource||!activeSource.page||!key)throw Error("Selecione uma página de PDF citada.");
  const vaultId=key, selected=activeSource;
  const query=new URLSearchParams({path:selected.path,page:String(selected.page)});
  const response=await fetch("/api/"+encodeURIComponent(vaultId)+"/preview?"+query,{headers:{"X-Cerra":"local"}});
  if(!response.ok){const error=await response.json();throw Error(error.detail||response.statusText);}
  const image=await response.blob();
  if(key!==vaultId||activeSource!==selected)return;
  clearPagePreview();
  pagePreviewUrl=URL.createObjectURL(image);
  $("previewTitle").textContent=selected.path+" · página "+selected.page;
  $("previewImage").alt="Página "+selected.page+" do PDF "+selected.path;
  $("previewImage").src=pagePreviewUrl;
  $("previewExcerpt").textContent=selected.excerpt;
  $("previewStatus").textContent="Renderizada localmente a partir do original.";
  $("sourcePreview").showModal();
});
$("recheck").onclick=action(models);$("chat").onsubmit=action(()=>round());
for(const [label,prompt] of [
  ["Briefing Pré-Reunião (10 min)","Sintetize o board pack em um briefing executivo de 10 minutos com desvios e decisões pendentes."],
  ["Raio-X Financeiro (@Financeiro)","@Financeiro faça o raio-x financeiro completo com o painel de indicadores básicos e alertas de margem e caixa."],
  ["Checar Consistência (@Auditor)","@Auditor verifique inconsistências entre os números, apresentações, DRE e atas anteriores."],
  ["Leitura na Lente 5P™","Analise os documentos sob a lente da Governança 5P™ (Propósito, Pessoas, Processos, Performance e Perpetuidade)."],
  ["Perguntas para a Mesa","Prepare as 7 perguntas mais críticas e não-reativas para levar à mesa do conselho."]
]){
  const button=make("button",label);button.type="button";button.onclick=()=>{$("question").value=prompt;$("question").focus();};$("actions").append(button);
}
action(()=>Promise.all([models(),vaults()]))();

