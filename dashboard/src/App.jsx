import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { Card } from '@astryxdesign/core/Card';
import {
  Activity, Bot, BrainCircuit, Boxes, ChevronRight, CircleDot, Cpu,
  Database, Gauge, GraduationCap, Layers3, Radar, RefreshCw, ShieldCheck,
  Sparkles, Volume2, Workflow, Zap, Mic, MicOff, Send, EyeOff
} from 'lucide-react';

const API = import.meta.env.VITE_NOVA_API_BASE || '';
const NAV = [
  ['overview', 'Apžvalga', Gauge], ['agents', 'Agentų komanda', Bot],
  ['learning', 'Mokymasis', GraduationCap], ['voice', 'Voice Center', Volume2], ['studio', 'Creative Studio', Layers3], ['skills', 'Įgūdžiai', Boxes],
  ['memory', 'Atmintis', Database], ['radar', 'Research Radar', Radar],
  ['activity', 'Veikla', Activity], ['integrations', 'Integracijos', Workflow]
];

async function apiGet(path) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4500);
  try {
    const response = await fetch(`${API}${path}`, { signal: controller.signal, cache: 'no-store' });
    if (!response.ok) throw new Error(`API ${response.status}`);
    return await response.json();
  } finally { clearTimeout(timer); }
}

function StatePill({ value }) {
  const state = String(value || 'unknown').toLowerCase();
  const label = ({ online: 'Prisijungta', ok: 'Veikia', enabled: 'Įjungta', running: 'Vykdo',
    completed: 'Užbaigta', idle: 'Laukia', failed: 'Klaida', planned: 'Suplanuota',
    installed_isolated_cli_verified: 'Įdiegta · izoliuota', adapter_ready: 'Adapteris paruoštas',
    dashboard_installed_build_verified: 'Dashboard ready',
    installed_mcp_verified: 'MCP verified',
    installed_cpu_tts_verified: 'Voicebox įdiegta',
    installed_local_ollama_mcp_verified: 'Ollama + MCP veikia',
    adapter_ready_app_not_installed: 'Adapter ready; app not installed',
    source_reviewed_adapter_ready_app_not_installed: 'MCP ready; app not installed',
    source_reviewed: 'Šaltinis patikrintas', not_installed: 'Neįdiegta' })[state] || state;
  return <span className={`state-pill state-${state}`}><i />{label}</span>;
}

function Metric({ icon: Icon, label, value, note }) {
  return <Card padding={3} className="metric-card"><div className="metric-top"><span>{label}</span><Icon size={17} /></div><strong>{value ?? '—'}</strong><small>{note}</small></Card>;
}

function Empty({ title = 'Duomenų nėra', detail = 'Šis modulis dar nepateikė duomenų.' }) {
  return <div className="empty"><CircleDot size={22} /><b>{title}</b><span>{detail}</span></div>;
}

function RobotPetView({ thinking = false, speaking = false }) {
  return <span className={'nova-pet-avatar ' + (thinking ? 'thinking' : '') + (speaking ? ' speaking' : '')} aria-label="NOVA robotukas">
    <svg viewBox="0 0 250 230" role="img" aria-hidden="true">
      <ellipse className="pet-shadow" cx="125" cy="205" rx="80" ry="9"/>
      <g className="pet-bob">
        <path className="pet-antenna" d="M125 54V39"/><circle className="pet-antenna-light" cx="125" cy="30" r="10"/>
        <rect className="pet-body" x="58" y="125" width="135" height="75" rx="30"/>
        <rect className="pet-head" x="35" y="55" width="180" height="120" rx="42"/>
        <g className="pet-eyes"><rect x="84" y="94" width="18" height="30" rx="4"/><rect x="148" y="94" width="18" height="30" rx="4"/></g>
        <path className="pet-mouth" d="M108 139 Q130 154 153 139"/>
      </g>
      {thinking && <text className="pet-thinking-dots" x="202" y="87">•••</text>}
    </svg><span className="pet-caption">NOVA ROBOTUKAS</span>
  </span>;
}

export default function App() {
  const [page, setPage] = useState('overview');
  const [data, setData] = useState({});
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(false);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [error, setError] = useState('');
  const [chatMessages, setChatMessages] = useState([]);
  const [chatInput, setChatInput] = useState('');
  const [scultaCode, setScultaCode] = useState('');
  const [bridgeOnline, setBridgeOnline] = useState(false);
  const [chatSending, setChatSending] = useState(false);
  const [voiceListening, setVoiceListening] = useState(false);
  const [chatNotice, setChatNotice] = useState('');
  const messageCursor = useRef(0);
  const recognitionRef = useRef(null);
  const nativeVoiceRef = useRef(false);
  const chatScrollRef = useRef(null);
  const [petVisible, setPetVisibleState] = useState(false);
  const [avatarSpeaking, setAvatarSpeaking] = useState(false);


  const refresh = useCallback(async () => {
    setLoading(true); setError('');
    const paths = {
      status: '/api/v1/status', agents: '/api/v1/agents', workers: '/api/v1/workers',
      skills: '/api/v1/skills', learning: '/api/v1/learning', memory: '/api/v1/memory',
      radar: '/api/v1/radar', events: '/api/v1/events?limit=20',
      integrations: '/api/v1/integrations'
    };
    const entries = await Promise.all(Object.entries(paths).map(async ([key, path]) => {
      try { return [key, await apiGet(path)]; }
      catch (e) { return [key, { unavailable: true, reason: e.message }]; }
    }));
    const next = Object.fromEntries(entries);
    setData(next);
    const ok = !next.status?.unavailable;
    setConnected(ok);
    if (!ok) setError('NOVA Local API nepasiekiamas. Paleisk NOVA API ir atnaujink duomenis.');
    setLastUpdated(new Date());
    setLoading(false);
  }, []);

  useEffect(() => { refresh(); const timer = setInterval(refresh, 15000); return () => clearInterval(timer); }, [refresh]);

  const pollDesktopBridge = useCallback(async () => {
    try {
      const health = await fetch('/desktop-api/health', { cache: 'no-store' });
      if (!health.ok) throw new Error('offline');
      setBridgeOnline(true);
      const stateResponse = await fetch('/desktop-api/state', { cache: 'no-store' });
      if (stateResponse.ok) {
        const desktopState = await stateResponse.json();
        setAvatarSpeaking(Boolean(desktopState.speaking));
      }
      const response = await fetch(`/desktop-api/messages?after=${messageCursor.current}`, { cache: 'no-store' });
      if (!response.ok) throw new Error('messages unavailable');
      const payload = await response.json();
      const incoming = payload.messages || [];
      if (incoming.length) {
        messageCursor.current = Math.max(messageCursor.current, ...incoming.map(item => item.id));
        setChatMessages(previous => [...previous, ...incoming].slice(-60));
         if (nativeVoiceRef.current && incoming.some(item => item.role === 'user' || item.role === 'system')) {
          nativeVoiceRef.current = false;
          setVoiceListening(false);
        }
      }
    } catch { setBridgeOnline(false); }
  }, []);

  useEffect(() => {
    pollDesktopBridge();
    const timer = setInterval(pollDesktopBridge, 300);
    return () => clearInterval(timer);
  }, [pollDesktopBridge]);

  useEffect(() => {
    if (chatScrollRef.current) chatScrollRef.current.scrollTop = chatScrollRef.current.scrollHeight;
  }, [chatMessages]);

  const submitChat = useCallback(async (rawMessage = chatInput) => {
    const message = String(rawMessage || '').trim();
    if (!message || chatSending) return;
    setChatSending(true);
    setChatNotice('');
    try {
      const response = await fetch('/desktop-api/chat', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message })
      });
      const payload = await response.json();
      if (!response.ok || !payload.accepted) throw new Error(payload.error || `HTTP ${response.status}`);
      setChatInput('');
      setChatNotice('Žinutė perduota NOVA. Atsakymas pasirodys šiame lange.');
      pollDesktopBridge();
    } catch { setChatNotice('Nepavyko pasiekti NOVA Desktop. Patikrink, ar NOVA programa paleista.'); }
    finally { setChatSending(false); }
  }, [chatInput, chatSending, pollDesktopBridge]);

  const startVoiceInput = useCallback(() => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    const startNativeVoice = async () => {
      try {
        const response = await fetch('/desktop-api/voice/native', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ start: true })
        });
        const payload = await response.json();
        if (!response.ok || !payload.accepted) throw new Error(payload.error || 'native_voice_failed');
        nativeVoiceRef.current = true;
        setVoiceListening(true);
        setChatNotice('NOVA Desktop mikrofonas įjungtas. Kalbėk lietuviškai.');
      } catch {
        setChatNotice('Nepavyko paleisti NOVA Desktop mikrofono. Patikrink, ar Desktop veikia ir ar Windows leidžia naudoti mikrofoną.');
      }
    };
    if (!SpeechRecognition) {
      startNativeVoice();
      return;
    }
    if (recognitionRef.current) {
      recognitionRef.current.stop();
      setChatNotice('Mikrofono klausymas stabdomas.');
      return;
    }
    const recognition = new SpeechRecognition();
    recognition.lang = 'lt-LT';
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onstart = () => {
      setVoiceListening(true);
      setChatNotice('Klausau... Kalbėk lietuviškai.');
      fetch('/desktop-api/voice', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ listening: true }) }).catch(() => {});
    };
    recognition.onresult = event => {
      const transcript = event.results?.[0]?.[0]?.transcript || '';
      if (transcript.trim()) submitChat(transcript);
      else setChatNotice('Nepavyko atpažinti kalbos. Bandyk dar kartą.');
    };
    recognition.onerror = event => {
      if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
        setChatNotice('Naršyklės mikrofonas neprieinamas. Bandau naudoti NOVA Desktop mikrofoną...');
        startNativeVoice();
      } else {
        setChatNotice(`Balso atpažinimo klaida: ${event.error}`);
      }
    };
    recognition.onend = () => {
      fetch('/desktop-api/voice', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ listening: false }) }).catch(() => {});
      if (!nativeVoiceRef.current) setVoiceListening(false);
      recognitionRef.current = null;
    };
    recognitionRef.current = recognition;
    try { recognition.start(); }
    catch { setVoiceListening(false); setChatNotice('Nepavyko paleisti mikrofono.'); }
  }, [submitChat]);

  useEffect(() => () => {
    if (recognitionRef.current) recognitionRef.current.stop();
  }, []);

  const setPetVisible = useCallback(visible => {
    setPetVisibleState(Boolean(visible));
    setChatNotice(visible ? 'NOVA robotukas parodytas avataro lange.' : 'NOVA robotukas paslėptas avataro lange.');
  }, []);

  const agents = data.agents?.agents || [];
  const workers = data.workers?.workers || [];
  const skills = data.skills?.skills || [];
  const events = data.events?.events || [];
  const integrations = data.integrations?.integrations || [];
  const counts = data.learning?.counts || {};
  const memoryCounts = data.memory?.counts || {};
  const title = NAV.find(item => item[0] === page)?.[1] || 'Apžvalga';
  const activeWorkers = workers.filter(x => x.state === 'running').length;
  const enabledSkills = skills.filter(x => x.status === 'enabled').length;

  const content = useMemo(() => {
    if (page === 'agents') return <section className="content-grid">
      <div className="section-heading"><div><span className="eyebrow">ORKESTRAVIMAS</span><h2>Agentų komanda</h2><p>Realios būsenos iš NOVA įvykių žurnalo.</p></div></div>
      <div className="cards-grid">{agents.map(a => <Card key={a.id} padding={3} className="agent-card"><div className="agent-icon"><Bot size={20}/></div><div className="row-between"><b>{a.name}</b><StatePill value={a.state}/></div><p>{a.description}</p><small>{a.last_activity ? new Date(a.last_activity).toLocaleString('lt-LT') : 'Veiklos įrašo nėra'}</small></Card>)}</div>
      <div className="section-heading"><div><span className="eyebrow">WORKERS</span><h2>Mini darbuotojai</h2></div></div>
      <div className="cards-grid">{workers.map(w => <Card key={w.id} padding={3} className="agent-card"><div className="row-between"><b>{w.name || w.id}</b><StatePill value={w.state}/></div><p>{w.description || (w.responsibilities || []).join(' · ')}</p><small>{w.worker_type || 'worker'}</small></Card>)}</div>
    </section>;

    if (page === 'learning' || page === 'skills') return <section className="content-grid">
      <div className="section-heading"><div><span className="eyebrow">KNOWLEDGE ENGINE</span><h2>{page === 'learning' ? 'Mokymosi centras' : 'Skills Manager'}</h2><p>Duomenys iš NOVA žinių saugyklos ir įgūdžių registro.</p></div></div>
      <div className="metric-grid">
        <Metric icon={GraduationCap} label="Išmoktos temos" value={counts.learned_topics ?? '—'} note="nova_knowledge.db"/>
        <Metric icon={Sparkles} label="Mokymosi įgūdžiai" value={counts.learned_skills ?? '—'} note="Registruoti įgūdžiai"/>
        <Metric icon={Boxes} label="Įgūdžių katalogas" value={skills.length} note={`${enabledSkills} įjungti`}/>
        <Metric icon={ShieldCheck} label="Tyrimų šaltiniai" value={counts.research_sources ?? '—'} note="Patikrinti įrašai"/>
      </div>
      {data.learning?.latest_topic && <Card padding={3}><span className="eyebrow">PASKUTINĖ TEMA</span><h3>{data.learning.latest_topic.topic}</h3><small>{data.learning.latest_topic.learned_at}</small></Card>}
      <div className="list-panel"><h3>Įgūdžių registras</h3>{skills.length ? skills.map(s => <div className="list-row" key={s.id}><div><b>{s.name}</b><small>{s.category || 'Bendras'} · {s.execution_mode || 'neapibrėžta'}</small></div><StatePill value={s.status}/></div>) : <Empty/>}</div>
    </section>;

    if (page === 'memory') return <section className="content-grid"><div className="section-heading"><div><span className="eyebrow">PERSISTENT CONTEXT</span><h2>NOVA atmintis</h2><p>Rodomi tik skaitikliai. Atminties turinys per Dashboard neatskleidžiamas.</p></div></div><div className="metric-grid"><Metric icon={Database} label="Pokalbio pranešimai" value={memoryCounts.chat_messages ?? '—'} note="nova_memory.db"/><Metric icon={BrainCircuit} label="Atminties įrašai" value={memoryCounts.memories ?? '—'} note="Privatus turinys paslėptas"/></div><Card padding={3}><div className="row-between"><b>Turinio apsauga</b><StatePill value="enabled"/></div><p className="muted">API grąžina tik skaitiklius ir nustatymą content_exposed=false.</p></Card></section>;

    if (page === 'voice') {
      const voicebox = integrations.find(x => x.id === 'voicebox');
      const voiceWorker = workers.find(x => x.id === 'voice_synthesis');
      return <section className="content-grid">
        <div className="section-heading"><div><span className="eyebrow">VOICE SYSTEM</span><h2>Balso centras</h2><p>NOVA balso grandinė ir pasirenkamas vietinis Voicebox variklis.</p></div></div>
        <div className="metric-grid">
          <Metric icon={Volume2} label="Numatytasis TTS" value="Edge TTS" note="Esamas aktyvus balso kelias"/>
          <Metric icon={Activity} label="Wake Word" value="Esamas" note="WakeWordWorker išsaugotas"/>
          <Metric icon={Bot} label="Balso darbuotojas" value={voiceWorker?.state || 'idle'} note="voice_synthesis kataloge"/>
          <Metric icon={Cpu} label="Voicebox API" value="127.0.0.1:17493" note="Pasirenkamas vietinis serveris"/>
        </div>
        <Card padding={3}>
          <div className="row-between"><b>Voicebox adapteris</b><StatePill value={voicebox?.status || 'unknown'}/></div>
          <p className="muted">Įdiegta Voicebox 0.7.2 su Kokoro 82M / Heart profiliu. Šis lengvas variklis generuoja anglų kalbą; lietuviškai NOVA ir toliau naudoja Edge TTS. Voicebox paleidžiamas pagal poreikį.</p>
          <div className="voice-actions">
            <button className="studio-action secondary" disabled={!bridgeOnline} onClick={() => submitChat('NOVA, patikrink Voicebox')}>Patikrinti Voicebox</button>
            <button className="studio-action" disabled={!bridgeOnline || voicebox?.enabled !== true || chatSending} onClick={() => submitChat('NOVA, išbandyk Voicebox angliškai')}>Išbandyti Voicebox (EN)</button>
          </div>
        </Card>
      </section>;
    }

    if (page === 'studio') {
      const sculta = integrations.find(x => x.id === 'sculta');
      const ohmygame = integrations.find(x => x.id === 'ohmygame');
      return <section className="content-grid">
        <div className="section-heading"><div><span className="eyebrow">CREATIVE WORKSPACE</span><h2>Kūrybinė studija</h2><p>3D modeliavimo ir žaidimų kūrimo darbo įrankiai.</p></div></div>
        <div className="cards-grid">
          <Card padding={3} className="agent-card">
            <div className="agent-icon"><Layers3 size={20}/></div>
            <div className="row-between"><b>Sculta 3D</b><StatePill value={sculta?.status || 'unknown'}/></div>
            <p>Kurti 3D geometriją per esamą Sculta MCP. Prieš vykdymą NOVA Desktop parodys atskirą patvirtinimo langą.</p>
            <textarea className="studio-code-input" value={scultaCode} onChange={event => setScultaCode(event.target.value)} placeholder={'flange = box(4, 2, 0.4)\n  | mat("brushed_steel", color=(0.55, 0.68, 0.85), metallic=0.9, roughness=0.25)\n  | cut(cyl(0.5, 1))'} rows={4} maxLength={20000} aria-label="Sculta 3D kodas"/>
            <button className="studio-action" disabled={!bridgeOnline || !scultaCode.trim() || chatSending || sculta?.enabled !== true} onClick={() => { submitChat(`NOVA, sukurk 3D modelį: ${scultaCode}`); setScultaCode(''); }}>Siųsti į NOVA / Sculta</button>
            <small>Eksportas: integrations/staging/sculta · GPL-3.0-or-later · reikalingas patvirtinimas Desktop lange</small>
          </Card>
          <Card padding={3} className="agent-card">
            <div className="agent-icon"><Boxes size={20}/></div>
            <div className="row-between"><b>OhMyGame</b><StatePill value={ohmygame?.status || 'unknown'}/></div>
            <p>Įdiegta OhMyGame beta 5.14 ir prijungtas vietinis Ollama qwen3.5:2b modelis. NOVA gali skaityti projektus, Canvas ir modelių būsenas. Projekto pasirinkimui reikalingas patvirtinimas; generavimas, Canvas redagavimas ir žaidimo valdymas lieka užblokuoti.</p>
            <div className="voice-actions">
              <button className="studio-action secondary" disabled={!bridgeOnline || ohmygame?.enabled !== true || chatSending} onClick={() => submitChat('NOVA, parodyk OhMyGame įrankius')}>Patikrinti MCP įrankius</button>
              <button className="studio-action" disabled={!bridgeOnline || ohmygame?.enabled !== true || chatSending} onClick={() => submitChat('NOVA, parodyk OhMyGame projektus')}>Parodyti projektus</button>
            </div>
            <small>Read-only pagal nutylėjimą · atidarymas patvirtinamas atskirai · generavimo veiksmai išjungti</small>
          </Card>
        </div>
      </section>;
    }

    if (page === 'radar') return <section className="content-grid"><div className="section-heading"><div><span className="eyebrow">INTELLIGENCE MONITOR</span><h2>Research Radar</h2><p>Stebimų temų ir naujų radinių santrauka.</p></div></div><div className="metric-grid"><Metric icon={Radar} label="Radar būsena" value={data.radar?.config?.enabled ? 'Įjungtas' : 'Išjungtas'} note="Pagal konfigūraciją"/><Metric icon={Zap} label="Radinių" value={data.radar?.counts?.items ?? '—'} note="Saugykloje"/><Metric icon={Activity} label="Neperskaityta" value={data.radar?.counts?.unread_items ?? '—'} note="Laukia peržiūros"/><Metric icon={Workflow} label="Vykdymai" value={data.radar?.counts?.runs ?? '—'} note="Išsaugoti ciklai"/></div></section>;

    if (page === 'activity') return <section className="content-grid"><div className="section-heading"><div><span className="eyebrow">EVENT STREAM</span><h2>Veiklos žurnalas</h2><p>Paskutiniai realūs EventBus įvykiai.</p></div></div><div className="list-panel">{events.length ? events.map((e,i) => <div className="list-row" key={e.id || e.timestamp || i}><div><b>{e.event}</b><small>{e.agent_name || e.worker_id || e.agent_key || 'NOVA'} · {e.timestamp ? new Date(e.timestamp).toLocaleString('lt-LT') : 'laikas nenurodytas'}</small></div><span className="event-dot"/></div>) : <Empty title="Įvykių nėra" detail="EventBus dar nepateikė įrašų."/>}</div></section>;

    if (page === 'integrations') return <section className="content-grid"><div className="section-heading"><div><span className="eyebrow">CONNECTED TOOLING</span><h2>Išorinės integracijos</h2><p>Registruotos jungtys ir jų reali parengimo būsena.</p></div></div><div className="cards-grid">{integrations.map(x => <Card key={x.id} padding={3} className="agent-card"><div className="row-between"><b>{x.name}</b><StatePill value={x.status}/></div><p>{x.role}</p><small>{x.version || x.execution_mode || 'Versija dar nenustatyta'}</small><div className="row-between"><span className="muted">{x.enabled ? 'Aktyvi' : 'Neaktyvi'}</span><StatePill value={x.enabled ? 'enabled' : 'planned'}/></div></Card>)}</div></section>;

    if (page === 'overview') return <section className="home-layout">
      <div className="home-center">
        <div className="home-greeting"><span className="eyebrow">NOVA PERSONAL AI</span><h1>Sveikas sugrįžęs į <em>NOVA</em> <span>✦</span></h1><p>Kuo šiandien galiu padėti?</p></div>
        <div className="home-core-panel" aria-label="NOVA sistemos ženklas">
          <div className="home-core-mark"><span>N</span><i /></div>
          <div className="home-core-copy">
            <span className="eyebrow">LOCAL-FIRST PERSONAL AI</span>
            <h2>NOVA <em>7.0</em></h2>
            <p>Viena sistema. Specializuoti agentai. Bendras intelektas.</p>
          </div>
          <div className="home-core-live"><i /> SISTEMA PARUOŠTA DARBUI</div>
        </div>
        <div className="home-suggestions">
        <button className="home-suggestion suggestion-left" onClick={() => setPage('radar')}>⌕ <span>Atlikti naują<br/>tyrimą</span></button>
        <button className="home-suggestion suggestion-right" onClick={() => setPage('studio')}>✧ <span>Atidaryti kūrybinę<br/>studiją</span></button>
        </div>
        <div className="home-status-line"><i/> {connected ? 'NOVA sistema prisijungusi' : 'Laukiama NOVA Local API'}</div>
        <div className="home-shortcuts">
          <button onClick={() => setPage('radar')}>⌕ <span>Smart Research</span></button>
          <button onClick={() => setPage('studio')}>▧ <span>Creative Studio</span></button>
          <button onClick={() => setPage('agents')}>✣ <span>Agentų komanda</span></button>
          <button onClick={() => setPage('voice')}>♫ <span>Balso centras</span></button>
        </div>
        <div className="home-chat-panel">
          <div className="home-chat-heading"><div><span className="eyebrow">NOVA LIVE CHAT</span><b>Pokalbis su NOVA</b></div><span className={bridgeOnline ? 'bridge-state online' : 'bridge-state'}><i/>{bridgeOnline ? 'DESKTOP PRISIJUNGĘS' : 'DESKTOP NEPASIEKIAMAS'}</span></div>
          <div className="home-chat-messages" ref={chatScrollRef}>
            {chatMessages.length ? chatMessages.map(item => <div key={item.id} className={`home-chat-message ${item.role}`}><b>{item.role === 'user' ? 'TU' : item.role === 'assistant' ? 'NOVA' : 'SISTEMA'}</b><span>{item.content}</span></div>) : <div className="chat-empty">Čia galėsi rašyti NOVA arba kalbėti mikrofonu. Pokalbis bus vykdomas pagrindinėje NOVA sistemoje.</div>}
          </div>
          <form className="home-chat-composer" onSubmit={event => { event.preventDefault(); submitChat(); }}>
            <input value={chatInput} onChange={event => setChatInput(event.target.value)} placeholder="Parašyk žinutę NOVA..." maxLength={4000} aria-label="Žinutė NOVA" />
            <button type="submit" className="chat-action send" disabled={!chatInput.trim() || chatSending || !bridgeOnline} title="Siųsti tekstą"><Send size={17}/></button>
            <button type="button" className={voiceListening ? 'chat-action listening' : 'chat-action'} onClick={startVoiceInput} disabled={!bridgeOnline} title="Kalbėti mikrofonu">{voiceListening ? <MicOff size={17}/> : <Mic size={17}/>}</button>
          </form>
          <div className="home-chat-footer"><span>{chatNotice || (bridgeOnline ? 'Tekstas ir mikrofonas siunčia užklausas tiesiai į NOVA Desktop.' : 'Paleisk NOVA Desktop, kad galėtum pradėti pokalbį.')}</span><div><button onClick={() => setPetVisible(true)} aria-pressed={petVisible}><Bot size={14}/> Rodyti robotuką</button><button onClick={() => setPetVisible(false)} aria-pressed={!petVisible}><EyeOff size={14}/> Slėpti</button></div></div>
        </div>
      </div>
      <aside className="home-right">
        <div className="home-side-panel"><div className="home-panel-title"><div><span className="eyebrow">CONNECTED TOOLS</span><h3>Integracijos</h3></div><button onClick={() => setPage('integrations')}>Visos ↗</button></div><div className="home-integration-grid">{integrations.slice(0,8).map(x=><button key={x.id} onClick={() => setPage('integrations')} title={x.role}><span className="integration-glyph">{(x.name || x.id || '?').slice(0,1).toUpperCase()}</span><b>{x.name}</b><StatePill value={x.status}/></button>)}</div></div>
        <div className="home-side-panel"><div className="home-panel-title"><div><span className="eyebrow">LIVE WORKERS</span><h3>Darbuotojų būsena</h3></div><button onClick={() => setPage('agents')}>Visi ↗</button></div>{workers.slice(0,4).map(w=><div className="home-task-row" key={w.id}><span className="task-state-dot"/><div><b>{w.name || w.id}</b><small>{w.description || w.id}</small></div><StatePill value={w.state}/></div>)}</div>
        <div className="home-side-panel home-productivity"><div className="home-panel-title"><div><span className="eyebrow">SYSTEM OVERVIEW</span><h3>NOVA produktyvumas</h3></div><span className="live-indicator"><i/> LIVE</span></div><div className="home-stats"><div><strong>{agents.length}</strong><small>AI agentai</small></div><div><strong>{activeWorkers}</strong><small>Vykdo dabar</small></div><div><strong>{counts.learned_topics ?? 0}</strong><small>Išmoktos temos</small></div></div><div className="home-progress"><span style={{width: String(workers.length ? Math.round((workers.filter(w=>w.state==='completed').length/workers.length)*100) : 0)+'%'}}/></div><small className="home-progress-note">Užbaigti workeriai pagal paskutinę būseną · {lastUpdated ? lastUpdated.toLocaleTimeString('lt-LT') : '—'}</small></div>
      </aside>
    </section>;
    return <section className="content-grid">
      <div className="hero-panel"><div className="hero-copy"><span className="eyebrow">PERSONAL AI OPERATING SYSTEM</span><h2>Sveikas sugrįžęs į <em>NOVA</em></h2><p>Viena sistema. Specializuoti agentai. Bendras intelektas.</p><div className="hero-actions"><Button label="Atnaujinti duomenis" icon={<RefreshCw size={15}/>} onClick={refresh} isLoading={loading}/><span className="live-indicator"><i/> {connected ? 'SISTEMA PRISIJUNGUSI' : 'API NEPASIEKIAMAS'}</span></div></div></div>
      <div className="metric-grid">
        <Metric icon={Cpu} label="Backend" value={data.status?.backend || '—'} note={data.status?.model || 'Modelis nepasiekiamas'}/>
        <Metric icon={Bot} label="AI agentai" value={agents.length} note="Užregistruoti specialistai"/>
        <Metric icon={Workflow} label="Workeriai aktyvūs" value={activeWorkers} note={`${workers.length} kataloge`}/>
        <Metric icon={ShieldCheck} label="Aktyvūs Skills" value={enabledSkills} note={`${skills.length} kataloge`}/>
      </div>
      <div className="section-heading"><div><span className="eyebrow">AGENT NETWORK</span><h2>Mini darbuotojų komanda</h2><p>Kiekvienas agentas turi aiškią atsakomybę.</p></div><button className="text-link" onClick={() => setPage('agents')}>Visi agentai <ChevronRight size={15}/></button></div>
      <div className="cards-grid">{workers.slice(0,4).map(w => <Card key={w.id} padding={3} className="worker-card"><div className="worker-avatar"><Bot size={18}/></div><div className="row-between"><b>{w.name || w.id}</b><StatePill value={w.state}/></div><p>{w.description || (w.responsibilities || []).join(' · ')}</p></Card>)}</div>
      <div className="bottom-grid"><div className="list-panel"><div className="panel-title"><h3>Naujausia veikla</h3><button className="text-link" onClick={() => setPage('activity')}>Visi įvykiai <ChevronRight size={14}/></button></div>{events.slice(0,5).map((e,i)=><div className="list-row" key={e.id || e.timestamp || i}><div><b>{e.event}</b><small>{e.agent_name || e.worker_id || 'NOVA'} · {e.timestamp ? new Date(e.timestamp).toLocaleTimeString('lt-LT') : '—'}</small></div><span className="event-dot"/></div>)}{!events.length && <Empty title="Laukiama įvykių"/>}</div><div className="list-panel"><div className="panel-title"><h3>Integracijų būklė</h3><button className="text-link" onClick={() => setPage('integrations')}>Atidaryti <ChevronRight size={14}/></button></div>{integrations.slice(0,5).map(x=><div className="list-row" key={x.id}><div><b>{x.name}</b><small>{x.role}</small></div><StatePill value={x.status}/></div>)}</div></div>
    </section>;
  }, [page, data, agents, workers, skills, events, integrations, counts, memoryCounts, connected, loading, refresh, activeWorkers, enabledSkills, chatMessages, chatInput, scultaCode, bridgeOnline, chatSending, voiceListening, chatNotice, avatarSpeaking, petVisible, submitChat, startVoiceInput, setPetVisible, chatScrollRef]);

  return <div className="app-shell">
    <aside className="sidebar"><div className="brand"><div className="brand-mark">N</div><div><b>NOVA</b><small>AI COMMAND CENTER</small></div></div><div className="side-label">WORKSPACE</div><nav>{NAV.map(([id,label,Icon])=><button key={id} className={page===id?'nav-item active':'nav-item'} onClick={()=>setPage(id)}><Icon size={17}/><span>{label}</span>{page===id&&<i/>}</button>)}</nav><div className="sidebar-bottom"><div className="mini-status"><span className="status-light"/><div><b>{connected?'Local API online':'Local API offline'}</b><small>127.0.0.1:8765</small></div></div><div className="sidebar-foot">NOVA 7.0 · LOCAL FIRST</div></div></aside>
    <main className="main-area"><header className="topbar"><div><span className="crumb">NOVA /</span><b>{title}</b></div><div className="top-actions"><span className="updated">{lastUpdated? `Atnaujinta ${lastUpdated.toLocaleTimeString('lt-LT')}`:'Laukiama duomenų'}</span><Button label="Atnaujinti" size="sm" variant="secondary" icon={<RefreshCw size={14}/>} onClick={refresh} isLoading={loading}/></div></header>
      {error&&<div className="api-warning"><CircleDot size={16}/>{error}</div>}
      <div className="page-content">{content}</div>
      <footer className="footer"><span>NOVA · PERSONAL AI OPERATING SYSTEM</span><span>LIVE DATA + DESKTOP CHAT · {connected && bridgeOnline ? 'CONNECTED' : 'WAITING FOR NOVA'}</span></footer>
    </main>
  </div>;
}
