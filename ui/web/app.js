const $ = (id) => document.getElementById(id);
const state = { sessionId:null, sessions:[], conversation:[], code:'', filename:'main.py', language:'unknown', confidence:0, model:'', turn:0, view:'chat', capabilities:[], events:[], dashboard:null };
const esc = (v='') => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const timeLabel = (v) => { if(!v) return ''; const d=new Date(v); return Number.isNaN(d.getTime())?'':d.toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}); };
async function api(url, options={}) { const r=await fetch(url,options); const d=await r.json(); if(!r.ok) throw new Error(d.error||'Request failed'); return d; }
function markdown(s='') {
  const text=String(s); const re=/```([\w+#.-]*)\s*\n([\s\S]*?)```/g; let out=''; let last=0; let m;
  while((m=re.exec(text))){ const prose=text.slice(last,m.index); if(prose) out+=`<div class="rich-text">${esc(prose).replace(/\n/g,'<br>')}</div>`; out+=`<div class="code-block"><div class="code-head"><span>${esc(m[1]||'code')}</span><button type="button" onclick="copyCode(this)">Copy</button></div><pre>${esc(m[2]||'')}</pre></div>`; last=re.lastIndex; }
  const tail=text.slice(last); if(tail) out+=`<div class="rich-text">${esc(tail).replace(/\n/g,'<br>')}</div>`; return out || '<div class="rich-text"></div>';
}
function copyCode(btn){ navigator.clipboard?.writeText(btn.closest('.code-block').querySelector('pre').textContent).then(()=>{btn.textContent='Copied';setTimeout(()=>btn.textContent='Copy',1200);}); }
function showDrawer(title,body){ $('drawerTitle').textContent=title; $('drawerBody').innerHTML=body; $('drawer').classList.remove('hidden'); }
function closeDrawer(){ $('drawer').classList.add('hidden'); }
function closeSidebar(){ document.body.classList.remove('sidebar-open'); $('mobileMenu').textContent='☰'; }
function renderSessions(){ const q=($('sessionSearch').value||'').toLowerCase(); const rows=state.sessions.filter(s=>(s.title+' '+s.preview).toLowerCase().includes(q)); $('sessionList').innerHTML=rows.length?rows.map(s=>`<div class="session-row"><button class="session-item ${s.id===state.sessionId?'selected':''}" onclick='openSession(${JSON.stringify(s.id)})'><div class="session-item-title">${esc(s.title)}</div><div class="session-item-meta">${esc(s.detected_language||'unknown')} · ${s.message_count||0} messages · ${esc(timeLabel(s.updated_at))}</div></button><button class="session-delete" title="Delete chat" aria-label="Delete ${esc(s.title)}" onclick='deleteSession(event,${JSON.stringify(s.id)})'>🗑</button></div>`).join(''):'<div class="empty-side">No saved chats yet.</div>'; }
async function refreshSessions(){ state.sessions=(await api('/api/sessions')).sessions||[]; renderSessions(); }
async function newChat(){ const s=await api('/api/sessions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:'New chat'})}); state.sessionId=s.id; state.conversation=[]; state.code=''; state.filename='main.py'; state.language='unknown'; state.confidence=0; state.model=''; state.turn=0; $('code').value=''; $('request').value=''; $('filename').value='main.py'; $('languageChip').textContent='Auto · waiting'; $('sessionTitle').textContent=s.title; $('turnPill').textContent='Turn 0'; renderMessages(); renderChatInsights(); await refreshSessions(); switchView('chat'); }
async function deleteSession(event,id){ event.preventDefault(); event.stopPropagation(); const session=state.sessions.find(s=>s.id===id); if(!session) return; if(!window.confirm(`Delete “${session.title}”? This conversation and its saved working code will be removed.`)) return; try { await api('/api/sessions/'+encodeURIComponent(id),{method:'DELETE'}); const wasActive=state.sessionId===id; state.sessions=state.sessions.filter(s=>s.id!==id); if(wasActive) await newChat(); else renderSessions(); } catch(e){ showDrawer('Could not delete chat',`<p>${esc(e.message)}</p>`); } }
async function openSession(id){ const s=await api('/api/sessions/'+encodeURIComponent(id)); state.sessionId=s.id; state.conversation=s.conversation||[]; state.code=s.code||''; state.filename=s.filename||'main.py'; state.language=s.detected_language||'unknown'; state.confidence=s.language_confidence||0; state.model=s.model||''; state.turn=Math.floor(state.conversation.length/2); $('code').value=state.code; $('filename').value=state.filename; $('sessionTitle').textContent=s.title; $('languageChip').textContent=`Auto · ${state.language}`; $('turnPill').textContent=`Turn ${state.turn}`; renderMessages(); renderChatInsights(); renderSessions(); switchView('chat'); closeSidebar(); }
function tracePanel(t){ const tr=t?.trace||{}; const events=tr.events||[]; return `<div class="trace-summary"><div class="evidence-grid"><div><span>Status</span><strong>${esc(tr.status||'available')}</strong></div><div><span>Intent</span><strong>${esc(t?.intent||tr.brain?.intent||'—')}</strong></div><div><span>Model</span><strong>${esc(t?.brain?.model||tr.brain?.model||'AUTO')}</strong></div></div><h3>What Mia did</h3>${events.length?events.map(e=>`<div class="trace-event"><div class="trace-event-head"><strong>${esc(e.stage||'step')}</strong><span>${esc(e.what||'')}</span></div><p><b>Why:</b> ${esc(e.why||'—')}</p><p><b>How:</b> ${esc(e.how||'—')}</p>${e.details&&Object.keys(e.details).length?`<pre class="trace-pre">${esc(JSON.stringify(e.details,null,2))}</pre>`:''}</div>`).join(''):'<p class="empty-state">No structured trace was persisted for this older turn.</p>'}<h3>Raw trace</h3><pre class="trace-pre">${esc(JSON.stringify(tr,null,2))}</pre></div>`; }
function feedbackState(index,type){ const m=state.conversation[index]; const td=m?.turnData||{}; const chosen=td.feedback; if(chosen===type) return `<button class="feedback-btn selected" disabled>${type==='agree'?'✓ Agree':'✓ Disagree'}</button>`; if(chosen) return `<button class="feedback-btn" disabled>${type==='agree'?'Agree':'Disagree'}</button>`; return `<button class="feedback-btn ${type}" onclick="feedback(${index},'${type}')">${type==='agree'?'👍 Agree':'👎 Disagree'}</button>`; }
function renderMessages(){
  const box=$('messages');
  if(!state.conversation.length){
    box.innerHTML=`<div class="empty-chat"><div class="hero-icon">✦</div><h2>Build, debug, and evolve — in one chat.</h2><p>Ask Mia to work with code, explain a project, find bugs, generate tests, or improve a capability. The resulting source is shown both here and in Working code.</p><div class="starter-row"><button onclick="starter('Review this code and find the most important bug.')">Review my code</button><button onclick="starter('Add validation and explain the changes.')">Improve code</button><button onclick="starter('Generate tests for this code.')">Generate tests</button></div></div>`;
    return;
  }
  box.innerHTML=state.conversation.map((m,i)=>{
    const user=m.role==='user';
    const td=m.turnData;
    const actions=!user&&td?`<div class="message-tools">${feedbackState(i,'agree')}${feedbackState(i,'disagree')}<button class="trace-btn" onclick='showDrawer("Reasoning trace",${JSON.stringify(tracePanel(td))})'>Trace</button></div>`:'';
    const agentStates=td?.agent_run?.agents||[];
    const tasks=td?.steps||[];
    const taskResults=td?.capability_results||[];
    const executionDetails=!user&&td?`<details class="execution-details">
      <summary>Execution details · ${tasks.length} planned task(s) · ${agentStates.filter(agent=>agent.status==='completed').length}/6 agents completed</summary>
      ${agentStates.length?`<div class="agent-mini-row">${agentStates.map(agent=>`<span class="agent-mini-state ${esc(agent.status)}"><b>${esc(agent.id)}</b> ${esc(agent.status)}</span>`).join('')}</div>`:''}
      ${tasks.length?`<ol class="task-result-list">${tasks.map((task,index)=>{
        const result=taskResults.find(item=>item.task_id===task.task_id)||{};
        const status=result.status||'pending';
        return `<li class="task-result-item"><div class="task-result-head"><b>${esc(task.task_id||('task_'+(index+1)))}</b><span class="task-state ${esc(status)}">${esc(status)}</span></div><p>${esc(task.instruction||task.reason||'Task instruction unavailable')}</p><small>${esc(task.capability_id||'No capability')} ${task.depends_on?.length?' · depends on '+esc(task.depends_on.join(', ')):''}</small>${result.summary?`<div class="task-result-summary">${esc(result.summary)}</div>`:''}${result.error?`<div class="task-result-error">${esc(result.error)}</div>`:''}</li>`;
      }).join('')}</ol>`:'<p class="task-result-empty">No capability task was executed.</p>'}
      ${td.learning_context?.m5_review?`<div class="m5-review"><b>M5 review</b><span>${esc(td.learning_context.m5_review.status||'reviewed')}</span><small>Python syntax: ${esc(td.learning_context.m5_review.python_ast_syntax||'not applicable')} · External project tests: ${td.learning_context.m5_review.external_project_tests_run?'run':'not run'}</small>${td.learning_context.m5_review.python_syntax_error?`<small class="task-result-error">${esc(td.learning_context.m5_review.python_syntax_error)}</small>`:''}</div>`:''}
    </details>`:'';
    return `<article class="message ${user?'user':'assistant'}"><div class="avatar">${user?'You':'M'}</div><div class="message-main"><div class="message-label">${user?'You':'Mia'}</div><div class="bubble">${user?`<div class="rich-text">${esc(m.content).replace(/\n/g,'<br>')}</div>`:markdown(m.content)}</div>${td?`<div class="turn-badges"><span>Auto · ${esc(td.language||'unknown')}</span>${td.capability_results?.length?`<span>Capabilities · ${esc([...new Set(td.capability_results.map(item=>item.name||item.capability_id))].join(', '))}</span>`:''}${td.brain?.model?`<span>Model · ${esc(td.brain.model)}</span>`:''}<span>${td.language_confidence?`${Math.round(td.language_confidence*100)}% confidence`:''}</span></div>`:''}${executionDetails}${actions}</div></article>`;
  }).join('');
  box.scrollTop=box.scrollHeight;
}
function renderChatInsights(){ const caps=[...new Set(state.conversation.flatMap(m=>m.turnData?.capability_results||[]).map(c=>c.name||c.capability_id).filter(Boolean))]; const ev=state.conversation.flatMap(m=>m.turnData?.trace?.events||[]).length; $('chatMeta').innerHTML=`<div class="chat-insights"><span><b>Language</b>${esc(state.language||'unknown')} ${state.confidence?`· ${Math.round(state.confidence*100)}%`:''}</span><span><b>Turns</b>${state.turn}</span><span><b>Capabilities</b>${caps.length?caps.map(esc).join(', '):'—'}</span><span><b>Trace steps</b>${ev||'—'}</span><span><b>Working code</b>${state.code?esc(state.filename||'code'):'empty'}</span></div>`; }
function starter(t){ $('request').value=t; $('request').focus(); }
async function send(){
  const request=$('request').value.trim();
  if(!request) return;
  if(!state.sessionId) await newChat();
  const code=$('code').value;
  state.code=code;
  $('sendBtn').disabled=true;
  $('sendBtn').textContent='Thinking…';
  const conversation=state.conversation.map(m=>({role:m.role,content:m.content,turnData:m.turnData}));
  try {
    const response=await fetch('/api/chat',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        session_id:state.sessionId,
        request,
        code,
        filename:$('filename').value||'main.py',
        model:state.model,
        conversation,
        timezone:reminderTimezone()
      })
    });
    let d;
    try { d=await response.json(); }
    catch (_) { throw new Error('Mia returned an unreadable response.'); }

    // HTTP 422 is a recorded failed/rejected assistant turn, not a transport error.
    // Keep that turn in the visible conversation instead of dropping it in catch().
    if(!response.ok && !(d && Array.isArray(d.conversation) && d.assistant_message)){
      throw new Error(d?.error||d?.assistant_message||`Chat request failed (${response.status})`);
    }
    state.language=d.language||'unknown';
    state.confidence=d.language_confidence||0;
    state.model=d.model||state.model;
    state.code=d.output_code??code;
    state.conversation=(d.conversation||[]).map(m=>({role:m.role,content:m.content,turnData:m.turnData}));
    const last=state.conversation.at(-1);
    if(last?.role==='assistant') last.turnData=d;
    state.turn=Math.floor(state.conversation.length/2);
    $('request').value='';
    $('code').value=state.code;
    $('languageChip').textContent=`Auto · ${state.language}`;
    $('sessionTitle').textContent=d.session?.title||$('sessionTitle').textContent;
    $('turnPill').textContent=`Turn ${state.turn}`;
    renderMessages();
    renderChatInsights();
    await refreshSessions();
    if($('speakReplies')?.checked) speakReply(last?.content||'');
  } catch(e) {
    state.conversation.push({role:'assistant',content:`I could not complete this turn.\\n\\n${e.message}`});
    renderMessages();
  } finally {
    $('sendBtn').disabled=false;
    $('sendBtn').textContent='Send ↗';
  }
}
let activeRecognition = null;
let activeRecorder = null;
let activeMicrophone = null;
function localVoiceLanguage(){
  const choice=$('voiceLanguage')?.value||'en-US';
  if(choice.toLowerCase().startsWith('ur')) return 'ur';
  if(choice.toLowerCase().startsWith('en')) return 'en';
  return 'auto';
}
function resetVoiceButton(){
  if($('voiceBtn')){
    $('voiceBtn').classList.remove('listening');
    $('voiceBtn').textContent='🎙 Voice';
  }
}
function stopVoiceCapture(){
  if(activeRecognition){
    try{activeRecognition.stop();}catch(_){}
  }
  if(activeRecorder&&activeRecorder.state!=='inactive'){
    activeRecorder.stop();
  }
}
function startBrowserVoiceInput(){
  const SpeechRecognition=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SpeechRecognition){
    showDrawer('Browser voice unavailable','<p>This browser does not provide speech recognition. Choose Local offline and install the local Whisper model, or type your message.</p>');
    return;
  }
  if(activeRecognition){activeRecognition.stop();return;}
  const recognition=new SpeechRecognition();
  activeRecognition=recognition;
  recognition.lang=$('voiceLanguage')?.value||'en-US';
  recognition.interimResults=false;
  recognition.maxAlternatives=1;
  recognition.continuous=false;
  recognition.onstart=()=>{
    $('voiceBtn').classList.add('listening');
    $('voiceBtn').textContent='● Listening…';
  };
  recognition.onresult=e=>{
    const transcript=e.results?.[0]?.[0]?.transcript?.trim();
    if(transcript){$('request').value=transcript;send();}
  };
  recognition.onerror=e=>{
    if(e.error!=='no-speech'&&e.error!=='aborted'){
      showDrawer('Browser voice error',`<p>${esc(e.error||'Speech recognition failed.')}</p>`);
    }
  };
  recognition.onend=()=>{
    activeRecognition=null;
    resetVoiceButton();
  };
  try{recognition.start();}
  catch(e){
    activeRecognition=null;
    resetVoiceButton();
    showDrawer('Could not start microphone',`<p>${esc(e.message)}</p>`);
  }
}
async function transcribeLocalVoice(blob,mimeType){
  const dataUrl=await new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result||''));
    reader.onerror=()=>reject(new Error('Could not read the recorded audio.'));
    reader.readAsDataURL(blob);
  });
  const audioBase64=dataUrl.split(',',2)[1]||'';
  const response=await fetch('/api/voice/transcribe',{
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({
      audio_base64:audioBase64,
      mime_type:mimeType||blob.type||'audio/webm',
      language:localVoiceLanguage()
    })
  });
  let data;
  try{data=await response.json();}
  catch(_){throw new Error('Mia returned an unreadable voice response.');}
  if(!response.ok) throw new Error(data?.error||`Local transcription failed (${response.status}).`);
  const transcript=String(data.text||'').trim();
  if(!transcript) throw new Error('No speech was detected. Please try again.');
  $('request').value=transcript;
  if($('chatMeta')) $('chatMeta').textContent=`Local offline voice · ${String(data.language||'auto').toUpperCase()}`;
  await send();
}
async function startLocalVoiceInput(){
  if(activeRecorder){
    if(activeRecorder.state!=='inactive') activeRecorder.stop();
    return;
  }
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){
    showDrawer('Local microphone unavailable','<p>This browser does not support local audio recording. Try a current Chromium-based browser or choose Browser recognition.</p>');
    return;
  }
  try{
    activeMicrophone=await navigator.mediaDevices.getUserMedia({audio:{
      channelCount:1,
      echoCancellation:true,
      noiseSuppression:true,
      autoGainControl:true
    }});
    const candidates=['audio/webm;codecs=opus','audio/webm','audio/mp4','audio/ogg;codecs=opus'];
    const mimeType=candidates.find(type=>MediaRecorder.isTypeSupported(type))||'';
    const recorder=mimeType?new MediaRecorder(activeMicrophone,{mimeType}):new MediaRecorder(activeMicrophone);
    const chunks=[];
    activeRecorder=recorder;
    recorder.ondataavailable=event=>{
      if(event.data&&event.data.size) chunks.push(event.data);
    };
    recorder.onstart=()=>{
      $('voiceBtn').classList.add('listening');
      $('voiceBtn').textContent='● Recording… tap to stop';
    };
    recorder.onerror=event=>{
      showDrawer('Local recording error',`<p>${esc(event.error?.message||'Audio recording failed.')}</p>`);
    };
    recorder.onstop=async()=>{
      const recordedMime=recorder.mimeType||mimeType||'audio/webm';
      const blob=new Blob(chunks,{type:recordedMime});
      activeRecorder=null;
      if(activeMicrophone){
        activeMicrophone.getTracks().forEach(track=>track.stop());
        activeMicrophone=null;
      }
      resetVoiceButton();
      if(!blob.size){
        showDrawer('No audio recorded','<p>Try recording again and speak after the recording indicator appears.</p>');
        return;
      }
      if(blob.size>16*1024*1024){
        showDrawer('Recording too large','<p>Keep voice messages under 16 MB and try again.</p>');
        return;
      }
      $('voiceBtn').textContent='Transcribing…';
      $('voiceBtn').disabled=true;
      try{
        await transcribeLocalVoice(blob,recordedMime);
      }catch(error){
        showDrawer('Offline transcription unavailable',`<p>${esc(error.message)}</p><p>Local voice needs the optional faster-whisper package and a preinstalled model. See the voice setup instructions in the repository README.</p>`);
      }finally{
        $('voiceBtn').disabled=false;
        resetVoiceButton();
      }
    };
    recorder.start(500);
    window.setTimeout(()=>{
      if(activeRecorder===recorder&&recorder.state!=='inactive') recorder.stop();
    },60000);
  }catch(error){
    if(activeMicrophone){
      activeMicrophone.getTracks().forEach(track=>track.stop());
      activeMicrophone=null;
    }
    activeRecorder=null;
    resetVoiceButton();
    showDrawer('Could not start local microphone',`<p>${esc(error.message||'Microphone permission was denied.')}</p>`);
  }
}
function startVoiceInput(){
  const mode=$('voiceMode')?.value||'local';
  if(mode==='browser') return startBrowserVoiceInput();
  return startLocalVoiceInput();
}
let activeLocalTtsAudio=null;
let activeLocalTtsUrl=null;
let localTtsStatus={};
async function loadLocalVoiceStatus(){
  try{
    const status=await api('/api/voice/status');
    localTtsStatus=status.local_tts||{};
    const inputOption=$('voiceMode')?.querySelector('option[value="local"]');
    if(inputOption){
      inputOption.textContent=status.available?'Local offline':'Local offline · setup needed';
    }
    const outputOption=$('ttsMode')?.querySelector('option[value="local"]');
    if(outputOption){
      outputOption.textContent=status.local_tts?.available
        ? 'Local system voice'
        : 'Local system voice · setup needed';
    }
  }catch(_){}
}
async function speakReply(text){
  const content=String(text||'').trim().slice(0,4000);
  if(!content) return;
  if(($('ttsMode')?.value||'browser')==='local'){
    try{
      if(activeLocalTtsAudio){
        activeLocalTtsAudio.pause();
        activeLocalTtsAudio.src='';
        activeLocalTtsAudio=null;
      }
      if(activeLocalTtsUrl){
        URL.revokeObjectURL(activeLocalTtsUrl);
        activeLocalTtsUrl=null;
      }
      const response=await fetch('/api/voice/synthesize',{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({text:content,language:localVoiceLanguage(),rate:175})
      });
      if(!response.ok){
        let detail;
        try{detail=await response.json();}catch(_){}
        throw new Error(detail?.error||`Local speech synthesis failed (${response.status}).`);
      }
      const blob=await response.blob();
      if(!blob.size) throw new Error('Local speech synthesis returned empty audio.');
      const objectUrl=URL.createObjectURL(blob);
      activeLocalTtsUrl=objectUrl;
      const audio=new Audio(objectUrl);
      activeLocalTtsAudio=audio;
      const releaseAudio=()=>{
        URL.revokeObjectURL(objectUrl);
        if(activeLocalTtsUrl===objectUrl) activeLocalTtsUrl=null;
        if(activeLocalTtsAudio===audio) activeLocalTtsAudio=null;
      };
      audio.onended=releaseAudio;
      audio.onerror=releaseAudio;
      try{
        await audio.play();
      }catch(playError){
        releaseAudio();
        throw playError;
      }
    }catch(error){
      const setupHint=localTtsStatus.backend==='windows-system-speech'?'Install a matching speech voice in Windows Settings.':'Install requirements-tts.txt and make sure the operating system has a matching speech voice.';
      showDrawer('Local speech output unavailable',`<p>${esc(error.message||'Could not play local speech.')}</p><p>${esc(setupHint)}</p>`);
    }
    return;
  }
  if(!('speechSynthesis' in window)) return;
  window.speechSynthesis.cancel();
  const utterance=new SpeechSynthesisUtterance(content);
  utterance.lang=$('voiceLanguage')?.value||'en-US';
  utterance.rate=1;
  window.speechSynthesis.speak(utterance);
}

async function feedback(messageIndex,type){ const m=state.conversation[messageIndex]; if(!m?.turnData) return; const td=m.turnData; const capability=td.capability_results?.at(-1)?.capability_id||''; try { const d=await api('/api/feedback',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({session_id:state.sessionId,turn_id:Math.ceil(messageIndex/2),feedback:type,request:td.intent||td.brain?.intent||'',code:td.output_code||state.code,language:td.language||state.language,language_confidence:td.language_confidence||state.confidence,capability_id:capability})}); m.turnData={...td,feedback:type,feedback_result:d.evolution}; renderMessages(); if(type==='agree'){ showDrawer('Feedback recorded',`<div class="feedback-result"><div class="evidence-grid"><div><span>Signal</span><strong>Positive</strong></div><div><span>Action</span><strong>Retain</strong></div><div><span>Evolution</span><strong>No new capability</strong></div></div><p>${esc(d.evolution?.reasoning||'The accepted result is retained as positive evidence for future reuse.')}</p></div>`); } else { const ev=d.evolution||{}; showDrawer(ev.decision==='create'?'Capability created':'Evolution analysis',evolutionPanel(ev)); await refreshEvolution(); } } catch(e){ showDrawer('Feedback error',`<p>${esc(e.message)}</p>`); } }
function evolutionPanel(e){ return `<div class="evidence-grid"><div><span>Decision</span><strong class="decision ${esc(e.decision||'defer')}">${esc(e.decision||'defer')}</strong></div><div><span>Disagreements</span><strong>${esc(e.disagreement_count)}</strong></div><div><span>Pattern</span><strong>${esc(e.failure_pattern||'—')}</strong></div></div><h3>Why</h3><p>${esc(e.reasoning||'No reasoning supplied.')}</p><h3>Evidence</h3><p>${esc(e.evidence_summary||'—')}</p>${e.created_capability_id?`<div class="created-callout"><strong>${esc(e.created_capability_id)} · ${esc(e.capability_name||'New capability')}</strong><p>This capability was registered through the Evolution layer and can now be reused.</p></div>`:''}<pre class="trace-pre">${esc(JSON.stringify(e,null,2))}</pre>`; }
async function loadArchitecture(){ const d=await api('/api/architecture'); $('architectureFlow').innerHTML=(d.layers||[]).map((l,i)=>`<button class="layer-card ${i===0?'first':''}" onclick='showDrawer(${JSON.stringify(esc(l.name))},${JSON.stringify(`<p>${esc(l.purpose)}</p><div class="chip-row">${(l.sub_components||[]).map(x=>`<span>${esc(x)}</span>`).join('')}</div>`)})'><span>L${String(l.number).padStart(2,'0')}</span><div><strong>${esc(l.name)}</strong><small>${esc(l.purpose)}</small></div><b>›</b></button>`).join('<div class="flow-line">↓</div>'); $('architectureAside').innerHTML=`<div class="eyebrow">SEPARATE SERVICE</div><h2>🧠 Brain</h2><p>The model intelligence remains separate from the ten layers and executable capabilities.</p><div class="evidence-grid"><div><span>Provider</span><strong>${esc(d.brain?.default_provider||'Ollama')}</strong></div><div><span>Replaceable</span><strong>${d.brain?.replaceable?'Yes':'No'}</strong></div></div><h3>Supporting subsystems</h3><div class="chip-row">${(d.supporting_subsystems||[]).map(x=>`<span>${esc(x)}</span>`).join('')}</div>`; }
async function loadCapabilities(){ state.capabilities=(await api('/api/capabilities')).capabilities||[]; renderCapabilities(); }
function renderCapabilities(){ const q=($('capSearch').value||'').toLowerCase(); const caps=state.capabilities.filter(c=>(c.name+' '+c.description+' '+c.id).toLowerCase().includes(q)); $('capGrid').innerHTML=caps.map(c=>`<article class="cap-card" onclick='showCapability(${JSON.stringify(c.id)})'><div class="cap-top"><span class="cap-id">${esc(c.id)}</span><span class="status ${c.usable?'active':'inactive'}">● ${esc(c.status)}</span></div><h3>${esc(c.name)}</h3><p>${esc(c.description)}</p><div class="cap-stats"><span>${c.generated?'Generated':'Seed'}</span><span>${esc(c.version)}</span><span>${c.reuse_count||0} uses</span></div>${c.failure_pattern?`<div class="grown-from">Grown from · ${esc(c.failure_pattern)}</div>`:''}</article>`).join('')||'<div class="empty-state">No capabilities match your search.</div>'; }
async function showCapability(id){ const c=state.capabilities.find(x=>x.id===id); if(!c) return; const lineage=await api('/api/evolution/capability/'+encodeURIComponent(id)); const p=lineage.provenance||{}; showDrawer(`${c.id} · ${c.name}`,`<div class="detail-stack"><div class="evidence-grid"><div><span>Status</span><strong>${esc(c.status)}</strong></div><div><span>Origin</span><strong>${esc(c.generated?'Generated':'Seed')}</strong></div><div><span>Created</span><strong>${esc(c.created_date||'Baseline')}</strong></div></div><h3>What it does</h3><p>${esc(c.description)}</p><h3>Why it exists</h3><p>${esc(p.reasoning||c.failure_pattern||'Seed capability defined by the SPS baseline.')}</p><h3>How it was created</h3><div class="flow-mini">${['Experience evidence','Meta-learning','Adaptation','Evolution reasoning','Validation','Capability Registry'].map(x=>`<span>${x}</span>`).join('→')}</div><h3>Lineage</h3><p>Parent: <strong>${esc(p.parent_capability_id||'Seed / no parent')}</strong></p><h3>Evidence</h3><p>${esc(p.evidence_summary||'—')}</p><h3>Trigger events</h3><pre class="trace-pre">${esc(JSON.stringify(lineage.events||[],null,2))}</pre></div>`); }
async function refreshEvolution(){ const d=await api('/api/evolution'); state.events=d.events||[]; const created=state.events.filter(e=>e.event_type==='capability_created').length; const disagreements=state.events.filter(e=>e.event_type==='disagreement').length; const agreements=state.events.filter(e=>e.event_type==='agreement').length; $('evolutionStats').innerHTML=[['Events',state.events.length],['Agreements',agreements],['Disagreements',disagreements],['Created',created]].map(x=>`<div class="stat"><span>${x[0]}</span><strong>${x[1]}</strong></div>`).join(''); $('evolutionTimeline').innerHTML=state.events.map(e=>`<article class="timeline-item"><div class="timeline-dot"></div><div><div class="timeline-top"><strong>${esc(e.event_type.replaceAll('_',' '))}</strong><span>${esc(timeLabel(e.timestamp))}</span></div><p>${esc(e.reasoning||e.evidence_summary||e.request||'')}</p>${e.decision?`<span class="decision-chip ${esc(e.decision)}">${esc(e.decision)}</span>`:''}${e.created_capability_id?`<button onclick='showCapability(${JSON.stringify(e.created_capability_id)})'>Open ${esc(e.created_capability_id)} →</button>`:''}</div></article>`).join('')||'<div class="empty-state">Evolution history will appear here after feedback.</div>'; }
function renderMetricCards(m){ const items=[['Layers',m.layers],['Core capabilities',m.core_capabilities],['Active capabilities',m.active_capabilities],['Conversations',m.conversations],['Evolution events',m.evolution_events]]; return items.map(x=>`<div class="overview-metric"><span>${esc(x[0])}</span><strong>${esc(x[1])}</strong></div>`).join(''); }
function renderBars(caps){ const max=Math.max(1,...caps.map(c=>Number(c.reuse_count||0))); return caps.sort((a,b)=>(b.reuse_count||0)-(a.reuse_count||0)).map(c=>`<button class="analytics-row" onclick='showDashboardCapability(${JSON.stringify(c.id)})'><span>${esc(c.id)} · ${esc(c.name)}</span><div class="bar-track"><i style="width:${Math.max(3,Math.round((Number(c.reuse_count||0)/max)*100))}%"></i></div><b>${esc(c.reuse_count||0)}</b></button>`).join('')||'<div class="empty-state">No capability usage yet.</div>'; }
async function showDashboardCapability(id){ if(!state.capabilities.length) state.capabilities=(await api('/api/capabilities')).capabilities||[]; await showCapability(id); }
function renderArchitectureGraph(a){ const layers=a.layers||[]; const layerNodes=layers.map(l=>`<button class="arch-node layer" onclick='showDrawer(${JSON.stringify(esc(l.name))},${JSON.stringify(`<p>${esc(l.purpose)}</p><div class="chip-row">${(l.sub_components||[]).map(x=>`<span>${esc(x)}</span>`).join('')}</div>`)})'><small>L${String(l.number).padStart(2,'0')}</small>${esc(l.name)}</button>`).join('<span class="arch-connector">›</span>'); return `<div class="arch-graph"><div class="arch-stage"><button class="arch-node primary" onclick='loadArchitecture()'>USER</button><span class="arch-connector">→</span><button class="arch-node primary" onclick='loadArchitecture()'>BRAIN</button><span class="arch-connector">→</span><button class="arch-node primary" onclick='switchView("capabilities")'>CAPABILITY REGISTRY</button></div><div class="arch-layer-label">10-LAYER SPS PIPELINE</div><div class="arch-layer-strip">${layerNodes}</div><div class="arch-stage"><span class="arch-connector">↓</span><button class="arch-node primary execution">EXECUTION</button></div></div>`; }
async function loadAgents(){
  try {
    const data=await api('/api/agents');
    const runs=data.runs||[];
    const latest=runs[0];
    const states=new Map((latest?.agents||[]).map(agent=>[agent.id,agent]));
    const completed=(latest?.agents||[]).filter(agent=>agent.status==='completed').length;
    const failed=(latest?.agents||[]).filter(agent=>agent.status==='failed').length;
    const blocked=(latest?.agents||[]).filter(agent=>agent.status==='blocked').length;
    const recovered=data.startup_recovery?.recovered_runs||0;
    $('agentOverview').innerHTML=[['Latest run',latest?latest.status.replaceAll('_',' '):'No runs'],['Agents completed',latest?completed+'/6':'0/6'],['Failed',failed],['Blocked',blocked],['Recovered at startup',recovered]].map(item=>`<div class="stat"><span>${esc(item[0])}</span><strong>${esc(item[1])}</strong></div>`).join('');
    $('agentTeam').innerHTML=(data.agents||[]).map(spec=>{
      const task=states.get(spec.id);
      const status=task?.status||'idle';
      const output=task?.output||task?.error||'Waiting for a run.';
      return `<article class="agent-card"><div class="agent-card-head"><span class="agent-card-id">${esc(spec.id)}</span><span class="agent-state ${esc(status)}">${esc(status)}</span></div><h3>${esc(spec.name)}</h3><p>${esc(spec.mission)}</p><div class="agent-output">${esc(output)}</div>${spec.depends_on?.length?`<p style="margin-top:8px">Depends on: ${esc(spec.depends_on.join(', '))}</p>`:'<p style="margin-top:8px">Entry stage</p>'}</article>`;
    }).join('');
    const subTasks=latest?.tasks||[];
    const subCompleted=subTasks.filter(task=>task.status==='completed').length;
    const subFailed=subTasks.filter(task=>task.status==='failed').length;
    const subBlocked=subTasks.filter(task=>task.status==='blocked').length;
    $('agentTaskBoard').innerHTML=subTasks.length?(
      `<div class="agent-task-summary">${subCompleted}/${subTasks.length} completed · ${subFailed} failed · ${subBlocked} blocked</div>`+
      subTasks.map((task,index)=>`<article class="agent-task-row"><div class="agent-task-row-head"><b>${esc(task.task_id||('task_'+(index+1)))}</b><span class="task-state ${esc(task.status||'pending')}">${esc(task.status||'pending')}</span></div><p>${esc(task.instruction||'')}</p><small>${esc(task.capability_id||'No capability')}${task.depends_on?.length?' · depends on '+esc(task.depends_on.join(', ')):''}</small>${task.summary?`<div class="task-result-summary">${esc(task.summary)}</div>`:''}${task.error?`<div class="task-result-error">${esc(task.error)}</div>`:''}</article>`).join('')
    ):'<div class="empty-state">The latest run has no capability subtasks. General conversation does not require code tasks.</div>';
    const reflections=data.reflections||[];
    const reflectionIssue=data.reflection_error||(data.startup_reflection_errors||[]).join('; ');
    const reflectionWarning=reflectionIssue
      ? `<div class="task-result-error">M6 reflection storage needs attention: ${esc(reflectionIssue)}. Existing run history remains available; the reflection file was not reset.</div>`
      : '';
    $('agentReflections').innerHTML=reflectionWarning+(reflections.length?reflections.map(reflection=>{
      const counts=reflection.task_counts||{};
      const actions=(reflection.next_actions||[]).map(action=>`<li>${esc(action)}</li>`).join('');
      return `<article class="agent-reflection-row"><div class="agent-reflection-head"><b>${esc(reflection.goal||'Agent run')}</b><span class="task-state ${esc(reflection.run_status||'unknown')}">${esc(String(reflection.run_status||'unknown').replaceAll('_',' '))}</span></div><div class="agent-reflection-counts">${esc(counts.completed||0)} completed · ${esc(counts.failed||0)} failed · ${esc(counts.blocked||0)} blocked</div><p>${esc(reflection.lesson||'No reflection recorded.')}</p>${actions?`<ul>${actions}</ul>`:''}<small>${esc(timeLabel(reflection.created_at))}</small></article>`;
    }).join(''):'<div class="empty-state">M6 reflections will appear after Mia records its first agent run.</div>');
    $('agentHistory').innerHTML=runs.length?runs.slice(0,10).map(run=>`<div class="agent-history-row"><div><strong>${esc(run.goal||'Agent task')}</strong><small>${esc(run.run_id||'')}</small></div><span>${esc(String(run.status||'unknown').replaceAll('_',' '))} · ${esc(timeLabel(run.created_at))}</span></div>`).join(''):'<div class="empty-state">Mia has not recorded an agent run yet.</div>';
  } catch(error) {
    $('agentOverview').innerHTML='';
    $('agentTeam').innerHTML=`<div class="empty-state">${esc(error.message)}</div>`;
    $('agentHistory').innerHTML='';
  }
}
async function loadKnowledge(query=''){
  try {
    const data=await api('/api/knowledge?q='+encodeURIComponent(query));
    const summary=data.summary||{};
    $('knowledgeOverview').innerHTML=[
      ['Indexed files',summary.indexed_files||0],
      ['Declared symbols',summary.symbols||0],
      ['Graph nodes',summary.nodes||0],
      ['Relationships',summary.edges||0],
      ['Changed this refresh',summary.changed_files||0]
    ].map(item=>`<div class="stat"><span>${esc(item[0])}</span><strong>${esc(item[1])}</strong></div>`).join('');
    const matches=data.matches||[];
    $('knowledgeResults').innerHTML=matches.length?matches.map(match=>{
      const symbols=(match.symbols||[]).map(symbol=>`<span>${esc(symbol.kind||'symbol')} · ${esc(symbol.name||symbol.qualified_name||'')}</span>`).join('');
      const imports=(match.imports||[]).map(esc).join(', ');
      return `<article class="knowledge-file-card"><header><strong>${esc(match.path)}</strong><small>${esc(match.language||'unknown')} · ${esc((match.matched_terms||[]).join(', '))}</small></header><div class="symbol-chips">${symbols||'<span>No declared symbols found</span>'}</div>${imports?`<div class="imports">Imports: ${imports}</div>`:''}</article>`;
    }).join(''):'<div class="empty-state">No matching source files or symbols. Try a function, class, module, or project term.</div>';
  } catch(error) {
    $('knowledgeOverview').innerHTML='';
    $('knowledgeResults').innerHTML=`<div class="empty-state">${esc(error.message)}</div>`;
  }
}
async function loadMemories(query=''){
  try {
    const data=await api('/api/memories?q='+encodeURIComponent(query));
    const memories=data.memories||[];
    $('memoryList').innerHTML=memories.length?memories.map(memory=>{
      const tags=(memory.tags||[]).map(tag=>`<span>${esc(tag)}</span>`).join('');
      return `<article class="memory-card"><div class="memory-card-head"><span class="memory-category">${esc(memory.category||'fact')}</span><button class="memory-delete" onclick='deleteMemory(${JSON.stringify(memory.id)})'>Delete</button></div><p>${esc(memory.content||'')}</p><div class="memory-tags">${tags}</div><small>${esc(timeLabel(memory.updated_at||memory.created_at))}</small></article>`;
    }).join(''):'<div class="empty-state">No saved memories match this search. Add an entry above to give Mia durable, user-approved context.</div>';
  } catch(error) {
    $('memoryList').innerHTML=`<div class="empty-state">${esc(error.message)}</div>`;
  }
}
async function saveMemory(event){
  event.preventDefault();
  const content=$('memoryText').value.trim();
  if(!content) return;
  const tags=$('memoryTags').value.split(',').map(tag=>tag.trim()).filter(Boolean);
  try {
    await api('/api/memories',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({content,category:$('memoryCategory').value,tags})});
    $('memoryNotice').textContent='Memory saved. Relevant entries can now be recalled in future chats.';
    $('memoryText').value='';
    $('memoryTags').value='';
    await loadMemories($('memorySearch').value||'');
  } catch(error) {
    $('memoryNotice').textContent=error.message;
  }
}
async function deleteMemory(id){
  if(!window.confirm('Delete this saved memory? Mia will no longer receive it as personal-memory context.')) return;
  try {
    await api('/api/memories/'+encodeURIComponent(id),{method:'DELETE'});
    $('memoryNotice').textContent='Saved memory deleted.';
    await loadMemories($('memorySearch').value||'');
  } catch(error) {
    $('memoryNotice').textContent=error.message;
  }
}
function reminderTimezone(){
  return Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC';
}
async function loadReminders(){
  try {
    const data=await api('/api/reminders');
    const items=data.reminders||[];
    $('reminderList').innerHTML=items.length?items.map(item=>{
      const dueMs=Date.parse(item.due_at);
      const overdue=item.status==='pending'&&Number.isFinite(dueMs)&&dueMs<=Date.now();
      const status=item.status==='completed'?'completed':(overdue?'overdue':'upcoming');
      const shownDate=Number.isFinite(dueMs)?new Date(dueMs).toLocaleString():'Unknown due time';
      return `<article class="reminder-card ${esc(item.status||'pending')}"><div class="reminder-card-head"><strong>${esc(item.title||'Reminder')}</strong><span class="reminder-status ${status}">${status}</span></div><div class="reminder-due">${esc(shownDate)} · ${esc(item.timezone||'UTC')}</div>${item.notified_at?`<div class="reminder-due">Queued for notification ${esc(timeLabel(item.notified_at))}</div>`:''}<div class="reminder-actions">${item.status==='completed'?'':`<button type="button" onclick='completeReminder(${JSON.stringify(item.id)})'>Complete</button>`}<button type="button" class="delete" onclick='deleteReminder(${JSON.stringify(item.id)})'>Delete</button></div></article>`;
    }).join(''):'<div class="empty-state">No reminders yet. Add one above to keep a task on your radar.</div>';
  } catch(error) {
    $('reminderList').innerHTML=`<div class="empty-state">${esc(error.message)}</div>`;
  }
}
async function createReminder(event){
  event.preventDefault();
  const title=$('reminderTitle').value.trim();
  const date=$('reminderDate').value;
  const time=$('reminderTime').value;
  if(!title||!date||!time) return;
  const localDate=new Date(`${date}T${time}`);
  if(Number.isNaN(localDate.getTime())){
    $('reminderNotice').textContent='Please choose a valid local date and time.';
    return;
  }
  const [year,month,day]=date.split('-').map(Number);
  const [hour,minute]=time.split(':').map(Number);
  if(localDate.getFullYear()!==year||localDate.getMonth()+1!==month||localDate.getDate()!==day||localDate.getHours()!==hour||localDate.getMinutes()!==minute){
    $('reminderNotice').textContent='That local time does not exist because of a daylight-saving clock change. Choose another time.';
    return;
  }
  if(localDate.getTime()<=Date.now()){
    $('reminderNotice').textContent='Choose a future date and time for this reminder.';
    return;
  }
  try {
    await api('/api/reminders',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title,due_at:localDate.toISOString(),timezone:reminderTimezone()})});
    $('reminderNotice').textContent='Reminder saved locally.';
    $('reminderTitle').value='';
    await loadReminders();
  } catch(error) {
    $('reminderNotice').textContent=error.message;
  }
}
async function completeReminder(id){
  try {
    await api('/api/reminders/'+encodeURIComponent(id)+'/complete',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    $('reminderNotice').textContent='Reminder completed.';
    await loadReminders();
  } catch(error) {
    $('reminderNotice').textContent=error.message;
  }
}
async function deleteReminder(id){
  if(!window.confirm('Delete this reminder?')) return;
  try {
    await api('/api/reminders/'+encodeURIComponent(id),{method:'DELETE'});
    $('reminderNotice').textContent='Reminder deleted.';
    await loadReminders();
  } catch(error) {
    $('reminderNotice').textContent=error.message;
  }
}
async function enableReminderNotifications(){
  if(!('Notification' in window)){
    $('reminderNotice').textContent='This browser does not support notifications. Reminders remain visible in this page.';
    return;
  }
  try {
    const permission=await Notification.requestPermission();
    $('reminderNotice').textContent=permission==='granted'?'Browser notifications enabled while Mia is open.': 'Notifications were not enabled; reminders remain visible in this page.';
    if(permission==='granted') await pollReminderNotifications();
  } catch(error) {
    $('reminderNotice').textContent=error.message;
  }
}
async function pollReminderNotifications(){
  if(!('Notification' in window)||Notification.permission!=='granted') return;
  try {
    const data=await api('/api/reminders/due');
    const due=data.reminders||[];
    for(const item of due){
      const reminderUrl='/api/reminders/'+encodeURIComponent(item.id||'');
      try {
        new Notification('Mia reminder',{body:String(item.title||'Reminder due'),tag:'mia-reminder-'+String(item.id||'')});
        await api(reminderUrl+'/notified',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
      } catch(error) {
        try { await api(reminderUrl+'/release',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}); } catch (_) {}
        const notice=$('reminderNotice');
        if(notice) notice.textContent='A reminder is due, but this browser could not confirm its notification. Mia will retry it on a later poll.';
      }
    }
    if(due.length) await loadReminders();
  } catch(error) {
    // The reminder list remains available even if browser notifications fail.
  }
}
function switchView(view){ state.view=view; document.querySelectorAll('.view').forEach(v=>v.classList.remove('active')); document.querySelectorAll('.side-nav').forEach(v=>v.classList.toggle('active',v.dataset.view===view)); const target=$(`view-${view}`); if(target) target.classList.add('active'); $('pageTitle').textContent=view[0].toUpperCase()+view.slice(1); closeSidebar(); if(view==='agents') loadAgents(); if(view==='knowledge') loadKnowledge($('knowledgeQuery').value||''); if(view==='memory') loadMemories($('memorySearch').value||''); if(view==='reminders') loadReminders(); if(view==='architecture') loadArchitecture(); if(view==='capabilities') loadCapabilities(); if(view==='evolution') refreshEvolution(); }
document.addEventListener('DOMContentLoaded',async()=>{ $('voiceBtn').onclick=startVoiceInput; await loadLocalVoiceStatus(); $('reminderTimezone').textContent='Timezone: '+reminderTimezone(); $('reminderForm').onsubmit=createReminder; $('enableReminderNotifications').onclick=enableReminderNotifications; $('refreshReminders').onclick=loadReminders; $('memoryForm').onsubmit=saveMemory; $('memorySearch').oninput=()=>loadMemories($('memorySearch').value||''); $('knowledgeForm').onsubmit=e=>{e.preventDefault();loadKnowledge($('knowledgeQuery').value||'');}; $('knowledgeRefresh').onclick=()=>loadKnowledge($('knowledgeQuery').value||''); $('newChatBtn').onclick=newChat; $('sessionSearch').oninput=renderSessions; $('chatForm').onsubmit=e=>{e.preventDefault();send();}; $('codeToggle').onclick=()=>$('codePanel').classList.toggle('hidden'); $('clearCode').onclick=()=>{$('code').value='';state.code='';renderChatInsights();}; $('drawerClose').onclick=closeDrawer; $('drawer').querySelector('.drawer-backdrop').onclick=closeDrawer; $('capSearch').oninput=renderCapabilities; $('mobileMenu').onclick=()=>{ const open=!document.body.classList.contains('sidebar-open'); document.body.classList.toggle('sidebar-open',open); $('mobileMenu').textContent=open?'×':'☰'; }; document.addEventListener('click',e=>{ if(window.innerWidth<=900&&document.body.classList.contains('sidebar-open')&&!$('sidebar').contains(e.target)&&e.target!==$('mobileMenu')) closeSidebar(); }); document.querySelectorAll('.side-nav').forEach(b=>b.onclick=()=>switchView(b.dataset.view)); await refreshSessions(); if(state.sessions[0]) await openSession(state.sessions[0].id); else await newChat(); if('Notification' in window&&Notification.permission==='granted') await pollReminderNotifications(); window.setInterval(pollReminderNotifications,30000); });