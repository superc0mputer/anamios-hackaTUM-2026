const $ = (selector) => document.querySelector(selector);

const disclosureProfiles = {
  no_preference: 'An ordinary, cooperative patient; shares secrets once the student asks respectfully and specifically.',
  downplays_everything: 'Minimizes at first; secrets emerge after specific, respectful follow-up.',
  anxious_talkative: 'Volunteers context and may digress; secrets need empathetic, focused follow-up.',
  shy_reserved: 'Gives brief answers at first; opens up with gentle rapport.',
  assertive: 'Answers directly about symptoms; holds back personal details until invited.',
  distrustful: 'Stays guarded until the student explains the purpose and builds rapport.',
  custom: 'Disclosure behavior is inferred from the custom description and selected mood.',
};

// Ages: how old each MetaHuman looks (unreal/VIPPatient/Scripts/patients.json). Unreal uses the
// chosen face if the case age is within 15 years, otherwise the closest age of the same gender.
const characters = [
  { id: 'man-01', label: 'Man 01 · about 50', gender: 'male', age: 50 },
  { id: 'man-02', label: 'Man 02 · about 72', gender: 'male', age: 72 },
  { id: 'man-03', label: 'Man 03 · about 25', gender: 'male', age: 25 },
  { id: 'woman-01', label: 'Woman 01 · about 58', gender: 'female', age: 58 },
  { id: 'woman-02', label: 'Woman 02 · about 76', gender: 'female', age: 76 },
  { id: 'woman-03', label: 'Woman 03 · about 28', gender: 'female', age: 28 },
];
const categories = ['symptoms', 'medical_history', 'medications', 'allergies', 'family_history', 'lifestyle', 'secrets'];
const stepTitles = ['Patient profile', 'Personality & mood', 'Condition', 'Clinical facts'];
const stepHints = [
  'Start with the patient’s identity and diagnosis.',
  'Choose how the patient behaves and feels at the start.',
  'Choose how the illness shows on the patient.',
  'Add the facts the patient can share during the interview.',
];
let currentStep = 0;
let toastTimer;
let savedCaseId = null;

function linesFrom(id) {
  return document.getElementById(id).value.split('\n').map((line) => line.trim()).filter(Boolean);
}

function makeCase() {
  const gender = $('#gender').value === 'other'
    ? $('#gender-other').value.trim()
    : $('#gender').value;
  const facts = Object.fromEntries(categories.map((category) => [
    category,
    linesFrom(category.replaceAll('_', '-')),
  ]));
  return {
    diagnosis: $('#diagnosis').value.trim(),
    character_id: $('#character-id').value,
    patient: {
      name: $('#name').value.trim(),
      age: Number.parseInt($('#age').value || '0', 10),
      gender,
      life_story: $('#life-story').value.trim(),
    },
    personality: {
      type: $('#personality-type').value,
      description: $('#personality-description').value.trim(),
      mood: $('#mood').value,
    },
    presentation: makePresentation(),
    ...facts,
  };
}

// How the illness shows on the MetaHuman; empty fields are left out.
function makePresentation() {
  const presentation = {};
  const pain = $('#pain').value.trim();
  if (pain !== '') presentation.pain = Number(pain);
  if ($('#breathing').value) presentation.breathing = $('#breathing').value;
  if ($('#discomfort').value) presentation.discomfort = Number($('#discomfort').value);
  const signs = [...document.querySelectorAll('#visible-signs input:checked')].map((box) => box.value);
  if (signs.length) presentation.visible_signs = signs;
  return presentation;
}

function showToast(message, error = false) {
  const toast = $('#toast');
  toast.textContent = message;
  toast.classList.toggle('error', error);
  toast.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('show'), 4500);
}

function visibleCharacters() {
  const gender = $('#gender').value;
  if (gender === 'male' || gender === 'female') {
    return characters.filter((character) => character.gender === gender);
  }
  return characters;
}

function selectCharacter(characterId) {
  const character = characters.find((item) => item.id === characterId);
  if (!character) return;
  $('#character-id').value = character.id;
  $('#character-title').textContent = character.label;
  $('#avatar-window').dataset.characterId = character.id;
  $('#character-options').querySelectorAll('button').forEach((button) => {
    const selected = button.dataset.characterId === character.id;
    button.classList.toggle('selected', selected);
    button.setAttribute('aria-pressed', String(selected));
  });
}

function renderCharacters() {
  const options = $('#character-options');
  const visible = visibleCharacters();
  options.replaceChildren();
  visible.forEach((character) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'character-option';
    button.dataset.characterId = character.id;
    button.setAttribute('aria-label', 'Select ' + character.label);
    button.innerHTML = '<span class="character-swatch" aria-hidden="true"><i></i></span><span>' + character.label + '</span>';
    button.addEventListener('click', () => selectCharacter(character.id));
    options.append(button);
  });
  const selected = visible.some((character) => character.id === $('#character-id').value)
    ? $('#character-id').value
    : visible[0].id;
  selectCharacter(selected);
}

function showStep(index) {
  currentStep = index;
  document.querySelectorAll('.wizard-step').forEach((panel, step) => {
    panel.hidden = step !== index;
  });
  $('#wizard-count').textContent = 'STEP ' + (index + 1) + ' OF ' + stepTitles.length;
  $('#wizard-title').textContent = stepTitles[index];
  $('#wizard-hint').textContent = stepHints[index];
  $('#progress-fill').style.width = (((index + 1) / stepTitles.length) * 100) + '%';
  document.querySelectorAll('[data-step-label]').forEach((label, step) => {
    label.classList.toggle('active', step === index);
    label.classList.toggle('complete', step < index);
  });
  $('#back-button').hidden = index === 0;
  $('#next-button').hidden = index === stepTitles.length - 1;
  $('#save-button').hidden = index !== stepTitles.length - 1;
  $('#status').textContent = '';
}

function validateCurrentStep() {
  const panel = document.querySelector('.wizard-step[data-step="' + currentStep + '"]');
  for (const field of panel.querySelectorAll(':required')) {
    if (!field.checkValidity()) {
      field.reportValidity();
      return false;
    }
  }
  return true;
}

function updateGenderFields() {
  const other = $('#gender').value === 'other';
  $('#gender-other-wrap').hidden = !other;
  $('#gender-other').required = other;
  renderCharacters();
}

$('#gender').addEventListener('change', updateGenderFields);
$('#personality-type').addEventListener('change', (event) => {
  const custom = event.target.value === 'custom';
  $('#personality-description').required = custom;
  $('#personality-description').placeholder = custom
    ? 'Describe how the patient behaves and how they reveal personal details'
    : 'Extra nuance: reactions, humour, and how the patient’s past shapes the conversation';
  $('#mapping-copy').textContent = disclosureProfiles[event.target.value];
});

$('#next-button').addEventListener('click', () => {
  if (!validateCurrentStep()) return;
  showStep(Math.min(currentStep + 1, stepTitles.length - 1));
  $('#wizard-heading').scrollIntoView({ behavior: 'smooth', block: 'start' });
});

$('#back-button').addEventListener('click', () => {
  showStep(Math.max(currentStep - 1, 0));
  window.scrollTo({ top: 0, behavior: 'smooth' });
});

$('#case-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!validateCurrentStep()) return;
  const button = $('#save-button');
  button.disabled = true;
  $('#status').textContent = 'Validating and saving…';
  try {
    const response = await fetch('/api/cases', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(makeCase()),
    });
    const result = await response.json();
    if (!response.ok) {
      const details = (result.details || []).slice(0, 5).join(' ');
      throw new Error(details || result.error || 'Could not save the case.');
    }
    $('#status').textContent = 'Saved ' + result.saved_as;
    showToast('Saved ' + result.saved_as);
    savedCaseId = result.case_id;
    $('#start-button').hidden = false;
  } catch (error) {
    $('#status').textContent = error.message;
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
});

// ---- Live interview: load the saved case, then talk to the patient in this page ----
// ElevenLabs browser SDK, loaded on demand (pinned version).
const ELEVENLABS_CLIENT_URL = 'https://cdn.jsdelivr.net/npm/@elevenlabs/client@1.36.1/+esm';
let liveAgentId = null;
let liveVoice = null;      // this patient's ElevenLabs voice from POST /case (engine/voices.py)
let conversation = null;
const agentBubbles = new Map();
// The agent's output format: mono 16-bit PCM at this rate (ElevenLabs agent setting).
const PATIENT_AUDIO_RATE = 16000;
let stage = null;          // WebSocket to the voice server, relays audio to Unreal
let unrealListeners = 0;   // MetaHuman clients connected; while > 0 the browser stays silent

// Same origin over HTTPS (tailscale serve maps /ws to the voice server), else the voice server port.
function stageUrl() {
  return location.protocol === 'https:'
    ? 'wss://' + location.host + '/ws/stage'
    : 'ws://' + location.hostname + ':8787/ws/stage';
}

// Where the patient's voice plays when a MetaHuman is connected. "unreal": through Unreal (needs headphones
// on the same machine, or the microphone hears the patient and interrupts her). "browser": here, where the
// browser's echo cancellation removes it from the microphone; Unreal then only moves the lips.
// ?voice=browser|unreal; the ?case= test view defaults to browser.
const VOICE_PARAMS = new URLSearchParams(location.search);
const VOICE_IN_BROWSER = (VOICE_PARAMS.get('voice') || (VOICE_PARAMS.get('case') ? 'browser' : 'unreal')) === 'browser';

function applyUnrealRouting() {
  if (!conversation) return;
  const viaUnreal = unrealListeners > 0 && !VOICE_IN_BROWSER;
  conversation.setVolume({ volume: viaUnreal ? 0 : 1 });
  $('#conversation-note').textContent = unrealListeners > 0
    ? (viaUnreal ? 'The patient speaks through the MetaHuman.' : 'The voice plays here; the MetaHuman moves its lips.')
    : '';
}

function openStage() {
  try {
    stage = new WebSocket(stageUrl());
  } catch (error) {
    stage = null;
    return;
  }
  stage.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.type === 'status') {
      unrealListeners = message.unreal || 0;
      applyUnrealRouting();
    }
  };
  stage.onclose = () => { stage = null; unrealListeners = 0; applyUnrealRouting(); };
}

function sendToStage(message) {
  if (stage && stage.readyState === WebSocket.OPEN) stage.send(JSON.stringify(message));
}

function setConversationState(state, label) {
  $('#conversation-state').dataset.state = state;
  $('#conversation-state').textContent = label;
}

function addBubble(role, text, responseId) {
  const log = $('#conversation-log');
  log.querySelector('.conversation-empty')?.remove();
  let bubble = responseId ? agentBubbles.get(responseId) : null;
  if (!bubble) {
    bubble = document.createElement('div');
    bubble.className = 'bubble ' + (role === 'agent' ? 'agent' : 'user');
    bubble.innerHTML = '<small></small><span></span>';
    bubble.querySelector('small').textContent = role === 'agent' ? 'Patient' : 'You';
    log.appendChild(bubble);
    if (responseId) agentBubbles.set(responseId, bubble);
  }
  bubble.querySelector('span').textContent = text;
  log.scrollTop = log.scrollHeight;
}

$('#start-button').addEventListener('click', async () => {
  if (!savedCaseId) return;
  const button = $('#start-button');
  button.disabled = true;
  $('#status').textContent = 'Loading the patient…';
  try {
    const response = await fetch('/api/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ case_id: savedCaseId }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Could not start the conversation.');
    liveAgentId = result.agent_id;
    liveVoice = result.voice || null;
    $('#status').textContent = 'Live now: ' + result.name + ', ' + result.age;
    $('#conversation-patient').textContent = 'Live now: ' + result.name + ', ' + result.age;
    $('#talk-link').href = result.talk_url || '#';
    $('#talk-link').hidden = !result.talk_url;
    $('#conversation-note').textContent = liveAgentId ? '' : 'Set ELEVENLABS_AGENT_ID in engine/.env to talk in the browser.';
    $('#conversation-panel').hidden = false;
    $('#conversation-panel').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (error) {
    $('#status').textContent = error.message;
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
});

$('#talk-button').addEventListener('click', async () => {
  if (!liveAgentId || conversation) return;
  if (!window.isSecureContext) {
    $('#conversation-note').textContent = 'The microphone only works over HTTPS (or localhost). Open this page through its https:// address.';
    return;
  }
  $('#talk-button').disabled = true;
  $('#conversation-note').textContent = '';
  setConversationState('connecting', 'Connecting…');
  try {
    const { Conversation } = await import(ELEVENLABS_CLIENT_URL);
    openStage();
    const options = {
      agentId: liveAgentId,
      // WebSocket mode delivers the patient's raw PCM in onAudio, which we relay to Unreal.
      connectionType: 'websocket',
      // The transcript shows what the patient says, not the voice's audio tags such as [sighs]
      stripAudioTags: true,
      onAudio: (base64Audio) => sendToStage({ type: 'audio', sample_rate: PATIENT_AUDIO_RATE, pcm_b64: base64Audio, audible: !VOICE_IN_BROWSER }),
      // The student talked over the patient: the MetaHuman stops speaking too
      onInterruption: () => sendToStage({ type: 'interrupt' }),
      onConnect: () => setConversationState('listening', 'Listening'),
      onDisconnect: () => {
        conversation = null;
        sendToStage({ type: 'state', state: 'idle' });
        if (stage) stage.close();
        setConversationState('idle', 'Not connected');
        $('#talk-button').hidden = false;
        $('#talk-button').disabled = false;
        $('#end-button').hidden = true;
      },
      onModeChange: ({ mode }) => {
        setConversationState(mode, mode === 'speaking' ? 'Patient is speaking' : 'Listening');
        // The MetaHuman looks attentive while the student talks (thinking comes from the voice server)
        if (mode === 'listening') sendToStage({ type: 'state', state: 'listening' });
      },
      onMessage: (payload) => {
        const role = payload.role || (payload.source === 'ai' ? 'agent' : 'user');
        addBubble(role, payload.message, role === 'agent' ? payload.response_id : null);
      },
      onError: (message) => {
        $('#conversation-note').textContent = String(message || 'Conversation error.');
      },
    };
    // One voice per patient; the agent must allow the tts voice_id and stability overrides
    const voice = liveVoice ? { overrides: { tts: { voiceId: liveVoice.voice_id, stability: liveVoice.stability } } } : null;
    try {
      conversation = await Conversation.startSession(voice ? { ...options, ...voice } : options);
    } catch (error) {
      // An agent that does not allow the override closes the session: start once more with its own voice
      const reason = String((error && (error.closeReason || error.message)) || error);
      if (!voice || !/override|not allowed/i.test(reason)) throw error;
      console.warn('ElevenLabs refused the per-patient voice, using the agent voice:', reason);
      if (!stage || stage.readyState >= WebSocket.CLOSING) openStage();
      conversation = await Conversation.startSession(options);
    }
    $('#talk-button').hidden = true;
    $('#end-button').hidden = false;
    applyUnrealRouting();
  } catch (error) {
    conversation = null;
    setConversationState('idle', 'Not connected');
    $('#conversation-note').textContent = error && error.name === 'NotAllowedError'
      ? 'Microphone access was blocked. Allow it in the browser and try again.'
      : 'Could not start the conversation: ' + (error && error.message ? error.message : error);
  } finally {
    $('#talk-button').disabled = false;
  }
});

$('#end-button').addEventListener('click', async () => {
  if (conversation) await conversation.endSession();
});

$('#mood').value = 'neutral';
$('#mapping-copy').textContent = disclosureProfiles[$('#personality-type').value];
renderCharacters();
showStep(0);

// Testing: open the page with ?case=<case_id> to talk to a saved case without filling in the form.
// The authoring form is hidden; the case is loaded right away (patient, face and voice), then Start talks.
(async () => {
  const id = new URLSearchParams(location.search).get('case');
  if (!id || !/^case-[0-9]{3,}$/.test(id)) return;
  savedCaseId = id;
  document.querySelector('.page-heading .eyebrow').textContent = 'TEST PATIENT';
  document.querySelector('.page-heading h1').innerHTML = 'Your patient<br><span>is ready.</span>';
  document.querySelector('.page-heading .hero-copy p:last-child').textContent =
    'Read the door note, then press Start conversation and talk.';
  for (const el of document.querySelectorAll('.character-preview, #wizard-heading, .wizard-step, #next-button, #back-button, #save-button')) {
    el.hidden = true;
    el.style.display = 'none';
  }
  $('#start-button').hidden = false;
  $('#status').textContent = 'Loading the patient…';
  try {
    const response = await fetch('/api/start', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ case_id: id }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Could not load the patient.');
    $('#status').textContent = result.name + ', ' + result.age + ' is ready. Press Start conversation.';
  } catch (error) {
    $('#status').textContent = 'Could not load ' + id + ': ' + error.message;
  }
})();
