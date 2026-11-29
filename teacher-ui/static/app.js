// VIP · Virtual Interview Patient — the website for teachers and students.
// One file, no build step. Sections: helpers · reference data · teacher (library, builder, responses)
// · student (patients, briefing, consultation, review) · start-up.
'use strict';

/* =========================================================================================
   helpers
   ========================================================================================= */
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

// Chromium on Windows flickers black boxes over the glass bars (backdrop-filter above the
// constantly repainted video canvas); styles.css gives Windows a plain translucent fill instead.
if (/Windows/i.test(navigator.userAgentData?.platform || navigator.userAgent)) {
  document.documentElement.classList.add('no-backdrop');
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === false || value == null) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key === 'html') node.innerHTML = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat()) {
    if (child != null && child !== false) node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
}

async function api(path, options = {}) {
  const init = { ...options, headers: { 'Content-Type': 'application/json', ...(options.headers || {}) } };
  if (init.body && typeof init.body !== 'string') init.body = JSON.stringify(init.body);
  let response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new Error('The VIP server is not reachable. Is it still running?');
  }
  let data = {};
  try { data = await response.json(); } catch { /* empty body */ }
  if (!response.ok) {
    const details = Array.isArray(data.details) ? ' ' + data.details.slice(0, 4).join(' ') : '';
    const error = new Error((data.error || data.detail || `Request failed (${response.status}).`) + details);
    error.status = response.status;
    throw error;
  }
  return data;
}

let toastTimer;
function toast(message, isError = false) {
  const node = $('#toast');
  node.textContent = message;
  node.classList.toggle('error', isError);
  node.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove('show'), isError ? 6500 : 4000);
}

/** A small modal. actions: [{label, value, kind}] -> resolves with the chosen value ('' on Esc).
    equal: the buttons share the width. */
function ask(title, body, actions, { equal = false } = {}) {
  const dialog = $('#confirm-dialog');
  if (dialog.open) dialog.close('');
  $('#confirm-title').textContent = title;
  $('#confirm-body').textContent = body;
  $('#confirm-actions').replaceChildren(...actions.map((action) =>
    el('button', { class: 'btn ' + (action.kind ? 'btn-' + action.kind : ''), value: action.value, text: action.label })));
  dialog.classList.toggle('equal-buttons', equal);
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise((resolve) => dialog.addEventListener('close', () => resolve(dialog.returnValue), { once: true }));
}

function clock(seconds) {
  const s = Math.max(0, seconds);
  return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
}

function storage(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch { /* private window: only a convenience */ }
  return null;
}

/* =========================================================================================
   reference data
   ========================================================================================= */
// The six MetaHumans (unreal/VIPPatient/Scripts/patients.json). Ages are how old each face looks.
// Unreal uses the chosen face if the case age is within 15 years, otherwise the closest age of the gender.
const FACES = [
  { id: 'man-01', name: 'Bruce', gender: 'male', age: 50, skin: '#c8987a', hair: '#4a3a2e', shirt: '#3f6f8f', bg: '#e1ecf2', style: 'short' },
  { id: 'man-02', name: 'Walter', gender: 'male', age: 72, skin: '#e2bba3', hair: '#d6d1ca', shirt: '#647a6c', bg: '#ebeee7', style: 'receding' },
  { id: 'man-03', name: 'Trey', gender: 'male', age: 25, skin: '#8a573c', hair: '#1d1511', shirt: '#2f4b66', bg: '#e2e9f2', style: 'short' },
  { id: 'woman-01', name: 'Lani', gender: 'female', age: 58, skin: '#b88264', hair: '#33261f', shirt: '#86566b', bg: '#f0e6ea', style: 'long' },
  { id: 'woman-02', name: 'Grace', gender: 'female', age: 76, skin: '#e8c7b2', hair: '#e4e0da', shirt: '#5b7690', bg: '#e6edf3', style: 'bob' },
  { id: 'woman-03', name: 'Sunita', gender: 'female', age: 28, skin: '#a46d4c', hair: '#15100d', shirt: '#2d7770', bg: '#e1f0ee', style: 'long' },
];
// Cases made by teachers show one plain picture per gender (the 3D patient still matches the age).
const BASIC_FACES = [
  { id: 'basic-man', skin: '#d2a488', hair: '#54443a', shirt: '#4a6d86', bg: '#e4edf3', style: 'short' },
  { id: 'basic-woman', skin: '#d2a488', hair: '#54443a', shirt: '#4a6d86', bg: '#e4edf3', style: 'long' },
  { id: 'basic-person', skin: '#9db2c1', hair: 'none', shirt: '#7d96a8', bg: '#e4edf3', style: '' },
];
const faceById = (id) => [...FACES, ...BASIC_FACES].find((face) => face.id === id) || FACES[0];

/** The face Unreal will actually show for this case (VIPCase.cpp rule). */
function effectiveFace(characterId, age, gender) {
  const chosen = FACES.find((face) => face.id === characterId);
  const years = Number(age);
  if (chosen && (!years || Math.abs(chosen.age - years) <= 15)) return chosen;
  const pool = FACES.filter((face) => face.gender === gender);
  const candidates = pool.length ? pool : FACES;
  if (!years) return chosen || candidates[0];
  return candidates.reduce((best, face) => (Math.abs(face.age - years) < Math.abs(best.age - years) ? face : best));
}

/** The picture for a case: the preset cases (case-100 to case-199, as in server.py) have their own face. */
function caseFace(caseId, characterId, age, gender) {
  if (/^case-1\d\d$/.test(caseId || '')) return effectiveFace(characterId, age, gender).id;
  return { male: 'basic-man', female: 'basic-woman' }[gender] || 'basic-person';
}

function portrait(characterId) {
  const f = faceById(characterId);
  const back = {
    long: `<path d="M19 29c0-12 6-19 13-19s13 7 13 19v15c-3 2-6 3-8 3V31H27v16c-2 0-5-1-8-3z" fill="${f.hair}"/>`,
    bob: `<path d="M19 30c0-12 6-19 13-19s13 7 13 19v7c-2 1-4 1-6 1V31H25v7c-2 0-4 0-6-1z" fill="${f.hair}"/>`,
  }[f.style] || '';
  const front = {
    short: `<path d="M20.5 25c-.5-9 4.5-15 11.5-15s12 6 11.5 15c-2-4-6-6.5-11.5-6.5S22.5 21 20.5 25z" fill="${f.hair}"/>`,
    receding: `<path d="M21 26c-.5-4 .5-7 2.5-9-.3 3 0 5 .5 7zM43 26c.5-4-.5-7-2.5-9 .3 3 0 5-.5 7z" fill="${f.hair}"/><path d="M24 17.5c2-3 5-4.5 8-4.5s6 1.5 8 4.5c-2.5-1-5-1.5-8-1.5s-5.5.5-8 1.5z" fill="${f.hair}" opacity=".8"/>`,
    long: `<path d="M20.5 26c.5-9 5-14.5 11.5-14.5S43 17 43.5 26c-3-5.5-7-8-11.5-8s-8.5 2.5-11.5 8z" fill="${f.hair}"/>`,
    bob: `<path d="M20.5 26c.5-9 5-14.5 11.5-14.5S43 17 43.5 26c-3-5-7-7-11.5-7s-8.5 2-11.5 7z" fill="${f.hair}"/>`,
  }[f.style] || '';
  return `<svg viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" fill="${f.bg}"/>${back}
    <path d="M8 66c1.5-13 11-20 24-20s22.5 7 24 20z" fill="${f.shirt}"/>
    <path d="M27 37h10v9.5c-1.5 2-3.2 3-5 3s-3.5-1-5-3z" fill="${f.skin}" filter="brightness(.9)"/>
    <ellipse cx="32" cy="27.5" rx="11" ry="13" fill="${f.skin}"/>${front}</svg>`;
}
function setPortrait(node, characterId) {
  const f = faceById(characterId);
  const img = el('img', {
    src: `/patients/${encodeURIComponent(f.id)}/neutral.jpg`,
    alt: '',
    onerror: () => { node.innerHTML = portrait(characterId); },
  });
  node.replaceChildren(img);
}

const PERSONALITIES = {
  no_preference: { label: 'Ordinary, cooperative', disclosure: 'Answers plainly; shares secrets once the student asks respectfully and specifically.' },
  downplays_everything: { label: 'Minimizing', disclosure: 'Plays things down at first; secrets come out after specific, respectful follow-up.' },
  anxious_talkative: { label: 'Anxious and talkative', disclosure: 'Volunteers context and drifts; secrets need empathetic, focused follow-up.' },
  shy_reserved: { label: 'Shy and reserved', disclosure: 'Brief answers at first; opens up with patience and gentle rapport.' },
  assertive: { label: 'Assertive', disclosure: 'Direct about symptoms; holds back personal details until invited.' },
  distrustful: { label: 'Distrustful', disclosure: 'Guarded until the student explains why they ask and builds trust.' },
  custom: { label: 'Custom', disclosure: 'Follows your description; secrets need trust and specific questions.' },
};
const BREATHING = { fast_shallow: 'Fast breathing', laboured: 'Laboured breathing', slow_deep: 'Slow, deep breathing' };
const SIGNS = { pale: 'Pale', sweaty: 'Sweaty', jaundice: 'Jaundice', cyanosis: 'Cyanosis', tired: 'Tired', flushed: 'Flushed', red_eyes: 'Red eyes' };
const GENDERS = { male: 'Man', female: 'Woman', non_binary: 'Non-binary' };
const FACT_FIELDS = ['symptoms', 'medical_history', 'medications', 'allergies', 'family_history', 'lifestyle', 'secrets'];

const genderLabel = (gender) => GENDERS[gender] || gender || '';
const personMeta = (age, gender) => [age ? age + ' years' : '', genderLabel(gender)].filter(Boolean).join(' · ');

function conditionChips(presentation = {}) {
  const chips = [];
  if (presentation.pain) chips.push(el('span', { class: 'chip warn', text: `Pain ${presentation.pain}/10` }));
  if (presentation.breathing && BREATHING[presentation.breathing]) chips.push(el('span', { class: 'chip warn', text: BREATHING[presentation.breathing] }));
  (presentation.visible_signs || []).forEach((sign) => chips.push(el('span', { class: 'chip', text: SIGNS[sign] || sign })));
  return chips;
}

/* =========================================================================================
   screens and roles
   ========================================================================================= */
const SCREENS = ['screen-landing', 'screen-teacher', 'screen-student', 'screen-briefing', 'screen-consult', 'screen-review'];
function show(screenId) {
  SCREENS.forEach((id) => { $('#' + id).hidden = id !== screenId; });
  $('#topbar').hidden = screenId === 'screen-consult';
  document.body.dataset.screen = screenId;
  window.scrollTo({ top: 0 });
}

let role = null;
async function selectRole(next) {
  if (Consult.active) {
    const choice = await ask('Leave the interview?', 'Your notes are not submitted if you leave now.', [
      { label: 'Stay', value: '' }, { label: 'Leave interview', value: 'leave', kind: 'danger' }]);
    if (choice !== 'leave') return;
    Consult.teardown();
  }
  Timers.stop();
  role = next;
  $('#role-switch').hidden = false;
  $$('#role-switch button').forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.role === next)));
  if (next === 'teacher') {
    show('screen-teacher');
    Teacher.showView('library');
  } else {
    show('screen-student');
    Student.loadPatients();
  }
}

/* =========================================================================================
   teacher
   ========================================================================================= */
const Teacher = {
  view: 'library',

  showView(view) {
    this.view = view;
    ['library', 'builder', 'responses'].forEach((name) => { $('#view-' + name).hidden = name !== view; });
    $$('.sidenav [data-view]').forEach((button) => {
      if (button.dataset.view === view) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    });
    if (view === 'library') this.loadLibrary();
    if (view === 'responses') Responses.load();
    if (view === 'builder' && Builder.mode === null) Builder.open('new');
    this.refreshCount();
    window.scrollTo({ top: 0 });
  },

  async refreshCount() {
    try {
      const { submissions } = await api('/api/practice-results');
      const open = submissions.filter((s) => !s.grade).length;
      $('#response-count').textContent = open;
      $('#response-count').hidden = !open;
      $('#response-count').title = `${open} awaiting review`;
    } catch { /* the count is a hint only */ }
  },

  async loadLibrary() {
    const own = $('#own-cases');
    const presets = $('#preset-cases');
    try {
      const { cases } = await api('/api/cases');
      const mine = cases.filter((c) => !c.preset);
      $('#own-count').textContent = mine.length ? `${mine.length} case${mine.length === 1 ? '' : 's'}` : '';
      own.replaceChildren(...(mine.length ? mine.map((c) => this.caseCard(c)) : [el('div', { class: 'empty', style: 'grid-column:1/-1' },
        el('h2', { text: 'No cases of your own yet' }),
        el('p', { text: 'Create one from scratch, or duplicate a preset below and adapt it.' }),
        el('button', { class: 'btn btn-primary', type: 'button', text: 'New case', onclick: () => Builder.open('new') }))]));
      presets.replaceChildren(...cases.filter((c) => c.preset).map((c) => this.caseCard(c)));
    } catch (error) {
      toast(error.message, true);
    }
  },

  caseCard(c) {
    const face = el('span', { class: 'portrait' });
    setPortrait(face, caseFace(c.case_id, c.character_id, c.age, c.gender));
    const chips = [
      el('span', { class: 'chip accent', text: (PERSONALITIES[c.personality] || {}).label || c.personality }),
      ...conditionChips(c.presentation),
    ];
    if (c.secrets) chips.push(el('span', { class: 'chip', text: `${c.secrets} secret${c.secrets === 1 ? '' : 's'}` }));
    const actions = c.preset
      ? [el('button', { class: 'btn btn-sm', type: 'button', text: 'View', onclick: () => Builder.openCase(c.case_id, 'view') }),
         el('button', { class: 'btn btn-sm', type: 'button', text: 'Duplicate', onclick: () => Builder.openCase(c.case_id, 'duplicate') })]
      : [el('button', { class: 'btn btn-sm', type: 'button', text: 'Edit', onclick: () => Builder.openCase(c.case_id, 'edit') }),
         el('button', { class: 'btn btn-sm btn-ghost', type: 'button', text: 'Duplicate', onclick: () => Builder.openCase(c.case_id, 'duplicate') }),
         el('button', { class: 'btn btn-sm btn-ghost', type: 'button', 'aria-label': 'Delete ' + c.name, text: 'Delete', onclick: () => this.deleteCase(c) })];
    return el('article', { class: 'card case-card' },
      el('div', { class: 'case-card-head' }, face, el('div', {},
        el('h3', { text: c.name }), el('p', { text: personMeta(c.age, c.gender) + ' · ' + c.case_id }))),
      el('div', { class: 'dx', title: 'Only teachers see the diagnosis' },
        el('span', { html: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>' }),
        el('span', { text: c.diagnosis })),
      el('div', { class: 'chips' }, chips),
      el('div', { class: 'case-card-foot' },
        el('span', { class: 'meta', text: `${c.submissions} response${c.submissions === 1 ? '' : 's'}` }),
        actions));
  },

  async deleteCase(c) {
    const choice = await ask(`Delete ${c.name}?`, `${c.case_id} is removed from the library and students can no longer choose it. This can’t be undone.`,
      [{ label: 'Cancel', value: '' }, { label: 'Delete case', value: 'delete', kind: 'danger' }]);
    if (choice !== 'delete') return;
    try {
      await api('/api/case?case_id=' + encodeURIComponent(c.case_id), { method: 'DELETE' });
      toast(`${c.name} was deleted.`);
      this.loadLibrary();
    } catch (error) {
      toast(error.message, true);
    }
  },
};

/* ---------- the 4-step builder ---------- */
const Builder = {
  mode: null,        // 'new' | 'edit' | 'view' | 'duplicate'
  caseId: null,
  step: 0,
  furthest: 0,
  steps: 4,

  async openCase(caseId, mode) {
    try {
      const { case: data } = await api('/api/case?case_id=' + encodeURIComponent(caseId));
      this.open(mode, data);
    } catch (error) {
      toast(error.message, true);
    }
  },

  open(mode, data = null) {
    this.mode = mode;
    this.caseId = mode === 'edit' || mode === 'view' ? data.case_id : null;
    $('#case-form').reset();
    $('#pain').value = 0;
    this.mood = data?.personality?.mood || 'neutral';   // not editable: the patient's face and voice start from it
    if (data) this.fill(data, mode === 'duplicate');
    this.original = this.caseId ? { character: data.character_id, gender: data.patient.gender } : null;
    const titles = {
      new: ['New case', 'Build a patient', 'Four short steps. Students only ever see the name, age and face.'],
      edit: ['Edit case · ' + this.caseId, data && data.patient.name, 'Changes apply the next time a student starts this patient.'],
      view: ['Preset · ' + this.caseId, data && data.patient.name, 'A ready-made scenario.'],
      duplicate: ['New case · copy', data && 'Copy of ' + data.patient.name, 'Adapt anything you like; saving creates a new case.'],
    }[mode];
    [$('#builder-eyebrow').textContent, $('#builder-title').textContent, $('#builder-sub').textContent] = titles;
    const readOnly = mode === 'view';
    $$('#case-form .step-panel').forEach((panel) => { panel.disabled = readOnly; });
    $('#preset-banner').hidden = !readOnly;
    this.furthest = mode === 'new' ? 0 : this.steps - 1;
    this.updateGender();
    this.updatePersonality();
    this.goto(0);
    $('#builder-status').textContent = '';
    $('#builder-status').classList.remove('error');
    if (Teacher.view !== 'builder') {
      Teacher.view = 'builder';
      ['library', 'builder', 'responses'].forEach((name) => { $('#view-' + name).hidden = name !== 'builder'; });
      $$('.sidenav [data-view]').forEach((button) => {
        if (button.dataset.view === 'builder' && mode === 'new') button.setAttribute('aria-current', 'page');
        else button.removeAttribute('aria-current');
      });
    }
    window.scrollTo({ top: 0 });
  },

  fill(data, asCopy) {
    const p = data.patient || {};
    $('#name').value = asCopy ? '' : (p.name || '');
    $('#name').placeholder = asCopy ? (p.name || 'Full name') : 'Full name';
    $('#age').value = p.age || '';
    const known = ['male', 'female', 'non_binary'].includes(p.gender);
    $('#gender').value = known ? p.gender : 'other';
    $('#gender-other').value = known ? '' : (p.gender || '');
    $('#life-story').value = p.life_story || '';
    $('#diagnosis').value = data.diagnosis || '';
    const personality = data.personality || {};
    $('#personality-type').value = personality.type || 'no_preference';
    $('#personality-description').value = personality.description || '';
    const pres = data.presentation || {};
    $('#pain').value = pres.pain || 0;
    $('#breathing').value = typeof pres.breathing === 'string' ? pres.breathing : '';
    const discomfort = pres.discomfort ? String([0.3, 0.6, 0.9].reduce((a, b) => (Math.abs(b - pres.discomfort) < Math.abs(a - pres.discomfort) ? b : a))) : '';
    $('#discomfort').value = discomfort;
    $$('#visible-signs input').forEach((box) => { box.checked = (pres.visible_signs || []).includes(box.value); });
    FACT_FIELDS.forEach((field) => { $('#' + field.replaceAll('_', '-')).value = (data[field] || []).join('\n'); });
  },

  read() {
    const gender = $('#gender').value === 'other' ? $('#gender-other').value.trim() : $('#gender').value;
    const lines = (id) => $('#' + id).value.split('\n').map((line) => line.trim()).filter(Boolean);
    const presentation = {};
    const pain = Number($('#pain').value);
    if (pain > 0) presentation.pain = pain;
    if ($('#breathing').value) presentation.breathing = $('#breathing').value;
    if ($('#discomfort').value) presentation.discomfort = Number($('#discomfort').value);
    const signs = $$('#visible-signs input:checked').map((box) => box.value);
    if (signs.length) presentation.visible_signs = signs;
    return {
      diagnosis: $('#diagnosis').value.trim(),
      // the 3D patient: the closest in age; an edited case keeps its own while the gender stays the same
      character_id: this.original?.gender === gender ? this.original.character : effectiveFace(null, $('#age').value, gender).id,
      patient: {
        name: $('#name').value.trim(),
        age: Number.parseInt($('#age').value || '0', 10),
        gender,
        life_story: $('#life-story').value.trim(),
      },
      personality: {
        type: $('#personality-type').value,
        description: $('#personality-description').value.trim(),
        mood: this.mood,
      },
      presentation,
      ...Object.fromEntries(FACT_FIELDS.map((field) => [field, lines(field.replaceAll('_', '-'))])),
    };
  },

  goto(step) {
    this.step = step;
    this.furthest = Math.max(this.furthest, step);
    $$('#case-form .step-panel').forEach((panel) => { panel.hidden = Number(panel.dataset.step) !== step; });
    $$('.step-tab').forEach((tab) => {
      const index = Number(tab.dataset.goto);
      tab.classList.toggle('done', index < step || (index <= this.furthest && index !== step));
      if (index === step) tab.setAttribute('aria-current', 'step'); else tab.removeAttribute('aria-current');
      tab.disabled = index > this.furthest;
    });
    const last = step === this.steps - 1;
    const readOnly = this.mode === 'view';
    $('#back-button').hidden = step === 0;
    $('#next-button').hidden = last;
    $('#save-button').hidden = !last || readOnly;
    $('#duplicate-button').hidden = !readOnly;
    $('#save-button').textContent = this.mode === 'edit' ? 'Save changes' : 'Save case';
    this.renderSummary();
  },

  validStep(step) {
    if (this.mode === 'view') return true;
    const panel = $(`#case-form .step-panel[data-step="${step}"]`);
    for (const field of $$('[required]', panel)) {
      if (!field.checkValidity()) {
        if (panel.hidden) this.goto(step);
        field.reportValidity();
        return false;
      }
    }
    return true;
  },

  next() {
    if (!this.validStep(this.step)) return;
    this.goto(Math.min(this.step + 1, this.steps - 1));
    $('#view-builder').scrollIntoView({ block: 'start', behavior: 'smooth' });
  },

  updateGender() {
    const other = $('#gender').value === 'other';
    $('#gender-other-wrap').hidden = !other;
    $('#gender-other').required = other;
    this.renderSummary();
  },

  updatePersonality() {
    const type = $('#personality-type').value;
    $('#personality-description').required = type === 'custom';
    $('#description-optional').textContent = type === 'custom' ? '(required for custom)' : '(optional)';
    $('#mapping-copy').textContent = PERSONALITIES[type].disclosure;
    this.renderSummary();
  },

  renderSummary() {
    $('#pain-out').textContent = $('#pain').value + '/10';
    const data = this.read();
    setPortrait($('#summary-portrait'), caseFace(this.caseId, data.character_id, data.patient.age, data.patient.gender));
    $('#summary-name').textContent = data.patient.name || $('#name').placeholder.replace('Full name', 'New patient');
    $('#summary-meta').textContent = personMeta(data.patient.age, data.patient.gender) || 'Age and gender';
    $('#summary-dx').textContent = data.diagnosis || '—';
    $('#summary-personality').textContent = PERSONALITIES[data.personality.type].label;
    const condition = conditionChips(data.presentation).map((chip) => chip.textContent);
    $('#summary-condition').textContent = condition.length ? condition.join(', ') : 'Looks well';
    const counts = FACT_FIELDS.map((field) => [field, data[field].length]).filter(([, n]) => n);
    $('#summary-facts').textContent = counts.length
      ? counts.map(([field, n]) => `${n} ${field.replaceAll('_', ' ')}`).join(' · ') : '—';
  },

  async save(event) {
    event.preventDefault();
    if (this.mode === 'view') return;
    for (let step = 0; step < this.steps; step += 1) if (!this.validStep(step)) return;
    const button = $('#save-button');
    const status = $('#builder-status');
    button.disabled = true;
    status.classList.remove('error');
    status.textContent = 'Saving…';
    try {
      const payload = this.read();
      const result = this.mode === 'edit'
        ? await api('/api/case?case_id=' + encodeURIComponent(this.caseId), { method: 'PUT', body: payload })
        : await api('/api/cases', { method: 'POST', body: payload });
      toast(this.mode === 'edit' ? `${result.name} was updated.` : `${result.name} is ready for students (${result.case_id}).`);
      this.mode = null;
      Teacher.showView('library');
    } catch (error) {
      status.classList.add('error');
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  },
};

/* ---------- responses ---------- */
const Responses = {
  async load() {
    try {
      const [{ cases }, { submissions }] = await Promise.all([api('/api/cases'), api('/api/practice-results')]);
      $('#stat-responses').textContent = submissions.length;
      $('#stat-ungraded').textContent = submissions.filter((s) => !s.grade).length;
      $('#stat-cases').textContent = cases.length;
      const byCase = Object.fromEntries(cases.map((c) => [c.case_id, c]));
      const list = $('#response-list');
      if (!submissions.length) {
        list.replaceChildren(el('div', { class: 'empty', style: 'border:0' },
          el('h2', { text: 'No responses yet' }), el('p', { text: 'Finished interviews appear here.' })));
        return;
      }
      list.replaceChildren(...submissions.slice().reverse().map((s) => {
        const c = byCase[s.case_id] || {};
        const pic = el('span', { class: 'portrait' });
        setPortrait(pic, caseFace(c.case_id, c.character_id, c.age, c.gender));
        return el('button', {
          class: 'response-row', type: 'button', role: 'option', 'aria-selected': 'false',
          onclick: (event) => this.select(s, event.currentTarget),
        }, pic, el('span', {}, el('strong', { text: s.student_name || 'Student' }), el('small', { text: `${s.patient_name} · ${new Date(s.submitted_at).toLocaleDateString()}` })),
        el('span', { class: 'chip ' + (s.grade ? 'ok' : 'warn'), text: s.grade ? `Grade ${s.grade}` : 'To review' }));
      }));
    } catch (error) {
      toast(error.message, true);
    }
  },

  select(s, row) {
    $$('#response-list .response-row').forEach((r) => r.setAttribute('aria-selected', 'false'));
    row.setAttribute('aria-selected', 'true');
    $('#grading-empty').hidden = true;
    $('#grading-form').hidden = false;
    $('#grading-submission-id').value = s.submission_id;
    $('#grading-case').textContent = `${s.patient_name} · ${s.case_id}`;
    $('#grading-student').textContent = s.student_name || 'Student';
    $('#grading-when').textContent = 'Submitted ' + new Date(s.submitted_at).toLocaleString() + (s.timed_out ? ' · time ran out' : '');
    $('#review-disease').textContent = s.student_diagnosis || 'No diagnosis given before time ran out.';
    $('#review-correct').textContent = s.correct_diagnosis || 'The case was deleted.';
    $('#review-symptoms').textContent = s.symptoms || '—';
    $('#review-notes').textContent = s.notes || '—';
    const ai = $('#review-ai');
    ai.hidden = !s.debrief?.parts;
    if (s.debrief?.parts) {
      const d = s.debrief;
      const score = debriefScore(d);
      const verdict = d.diagnosis ? (DIAGNOSIS_VERDICTS[d.diagnosis.verdict] || DIAGNOSIS_VERDICTS.none) : null;
      ai.replaceChildren(
        el('span', { class: 'ai-label', text: 'Practice feedback the student sees' }),
        el('div', { class: 'ai-row' },
          score.overall != null ? el('strong', { class: 'ai-score', text: `${score.overall}/100` }) : null,
          verdict ? el('span', { class: `chip ${verdict.tone}`, text: `Diagnosis: ${verdict.label.toLowerCase()}` }) : null),
        el('p', { text: [
          score.history != null ? `History: ${factCount(d.facts || []).sentence} (${score.history}%)` : '',
          score.talk != null ? `communication ${score.commPoints} of ${score.commMax} points (${score.talk}%)` : '',
        ].filter(Boolean).join(', ') }),
        (d.next_time || []).length ? el('ul', {}, ...d.next_time.map((n) => el('li', { text: `${n.action || n.title}: ${n.why}` }))) : null);
    }
    const lines = s.transcript || [];
    $('#review-transcript-wrap').hidden = !lines.length;
    $('#review-transcript').replaceChildren(...lines.map((line) =>
      el('div', { class: 'line ' + line.role }, el('b', { text: line.role === 'patient' ? 'Patient' : 'Student' }), el('span', { text: line.text }))));
    $('#teacher-grade').value = s.grade || '';
    $('#teacher-feedback').value = s.feedback || '';
  },

  async save(event) {
    event.preventDefault();
    if (!$('#teacher-grade').reportValidity()) return;
    const button = $('#save-grade-button');
    button.disabled = true;
    try {
      await api('/api/grade', { method: 'POST', body: {
        submission_id: $('#grading-submission-id').value, grade: $('#teacher-grade').value, feedback: $('#teacher-feedback').value.trim(),
      } });
      toast('Review saved. The student sees it on their review page.');
      const id = $('#grading-submission-id').value;
      await this.load();
      Teacher.refreshCount();
      const { submissions } = await api('/api/practice-results');
      const again = submissions.find((s) => s.submission_id === id);
      const index = submissions.slice().reverse().findIndex((s) => s.submission_id === id);
      if (again && index >= 0) this.select(again, $$('#response-list .response-row')[index]);
    } catch (error) {
      toast(error.message, true);
    } finally {
      button.disabled = false;
    }
  },
};

/* =========================================================================================
   student
   ========================================================================================= */
const Timers = {
  handle: null,
  stop() { clearInterval(this.handle); this.handle = null; },
  run(seconds, onTick, onDone) {
    this.stop();
    // counted against the clock, so it stays right when the browser slows a background tab
    const end = Date.now() + seconds * 1000;
    onTick(seconds);
    this.handle = setInterval(() => {
      const left = Math.max(0, Math.round((end - Date.now()) / 1000));
      onTick(left);
      if (left <= 0) { this.stop(); onDone(); }
    }, 1000);
  },
};

const Student = {
  caseId: null,
  info: null,            // {name, age, gender, character_id}
  results: [],

  name() { return $('#student-display-name').value.trim(); },

  async loadPatients() {
    $('#student-display-name').value = storage('vip-student-name') || '';
    const grid = $('#patient-grid');
    try {
      const [{ cases }, mine] = await Promise.all([
        api('/api/student-cases'),
        this.name() ? api('/api/my-results?student_name=' + encodeURIComponent(this.name())) : Promise.resolve({ submissions: [] }),
      ]);
      this.results = mine.submissions;
      if (!cases.length) {
        grid.replaceChildren(el('div', { class: 'empty', style: 'grid-column:1/-1' },
          el('h2', { text: 'No patients yet' }), el('p', { text: 'Your teacher adds practice cases here.' })));
        return;
      }
      grid.replaceChildren(...cases.map((c) => this.card(c)));
    } catch (error) {
      toast(error.message, true);
    }
  },

  card(c) {
    const pic = el('span', { class: 'portrait' });
    setPortrait(pic, caseFace(c.case_id, c.character_id, c.age, c.gender));
    const done = this.results.filter((r) => r.case_id === c.case_id).pop();
    const status = done
      ? el('span', { class: 'chip ' + (done.grade ? 'ok' : 'accent'), text: done.grade ? `Graded · ${done.grade}` : 'Submitted' })
      : el('span', { class: 'chip', text: 'New' });
    const buttons = done
      ? [el('button', { class: 'btn btn-sm', type: 'button', text: 'Review', onclick: () => this.showReview({ ...done, face: caseFace(c.case_id, c.character_id, c.age, c.gender), patient_age: c.age, patient_gender: c.gender }) }),
         el('button', { class: 'btn btn-sm btn-primary', type: 'button', text: 'Practise again', onclick: () => this.openBriefing(c) })]
      : [el('button', { class: 'btn btn-sm btn-primary', type: 'button', text: 'Start', onclick: () => this.openBriefing(c) })];
    return el('article', { class: 'card patient-card' + (done ? ' done' : '') },
      pic,
      el('div', { class: 'patient-card-who' }, el('h3', { text: c.name }), el('p', { text: personMeta(c.age, c.gender) })),
      status,
      el('div', { class: 'patient-card-foot' }, buttons));
  },

  async openBriefing(c) {
    if (!this.name()) {
      $('#student-display-name').focus();
      toast('Enter your name or student ID first.', true);
      return;
    }
    storage('vip-student-name', this.name());
    try {
      const briefing = await api('/api/briefing?case_id=' + encodeURIComponent(c.case_id));
      this.caseId = c.case_id;
      this.info = { ...briefing.patient, character_id: briefing.character_id };
      const face = caseFace(this.caseId, briefing.character_id, briefing.patient.age, briefing.patient.gender);
      setPortrait($('#briefing-portrait'), face);
      $('#briefing-name').textContent = briefing.patient.name;
      $('#briefing-meta').textContent = personMeta(briefing.patient.age, briefing.patient.gender);
      show('screen-briefing');
      Timers.run(120, (left) => { $('#briefing-timer').textContent = clock(left); }, () => this.begin());
    } catch (error) {
      toast(error.message, true);
    }
  },

  begin() {
    Timers.stop();
    Consult.enter(this.caseId, this.info);
  },

  /** ?case=<case_id>: the start view for one saved case, without the role picker, name or reading timer.
   *  The patient is loaded at once (face in Unreal, voice), so Start interview goes straight to the room. */
  async openDirect(caseId) {
    role = 'student';
    $('#student-display-name').value = storage('vip-student-name') || 'Test';
    try {
      const briefing = await api('/api/briefing?case_id=' + encodeURIComponent(caseId));
      this.caseId = caseId;
      this.info = { ...briefing.patient, character_id: briefing.character_id };
      const face = caseFace(this.caseId, briefing.character_id, briefing.patient.age, briefing.patient.gender);
      setPortrait($('#briefing-portrait'), face);
      $('#briefing-name').textContent = briefing.patient.name;
      $('#briefing-meta').textContent = personMeta(briefing.patient.age, briefing.patient.gender);
      $('#briefing-timer').closest('.timer').hidden = true;
      $('#screen-briefing .briefing-foot span').textContent = 'Read the door note, then start the interview.';
      $('#screen-briefing [data-action="to-patients"]').hidden = true;
      show('screen-briefing');
      api('/api/start', { method: 'POST', body: { case_id: caseId } }).catch((error) => toast(error.message, true));
    } catch (error) {
      show('screen-landing');
      toast('Could not open ' + caseId + ': ' + error.message, true);
    }
  },

  toPatients() {
    Timers.stop();
    show('screen-student');
    this.loadPatients();
  },

  /* ---------- submit ---------- */
  /** Saves the interview and shows the summary. The interview stays open until it is saved, so nothing is lost. */
  async submit(timedOut = false) {
    const body = {
      case_id: this.caseId,
      student_name: this.name() || storage('vip-student-name') || 'Student',
      student_diagnosis: $('#student-diagnosis').value.trim(),
      symptoms: $('#student-symptoms').value.trim(),
      notes: $('#student-notes').value.trim(),
      timed_out: timedOut,
      transcript: Consult.cleanTranscript(),
    };
    const result = await api('/api/practice-results', { method: 'POST', body });
    Timers.stop();
    Consult.teardown();
    $('#notes-form').reset();
    this.showReview({ ...body, submission_id: result.submission_id, correct_diagnosis: result.correct_diagnosis,
      patient_name: result.patient_name, grade: null, feedback: '',
      face: this.info ? caseFace(this.caseId, this.info.character_id, this.info.age, this.info.gender) : null,
      patient_age: this.info?.age, patient_gender: this.info?.gender, submitted_at: new Date().toISOString() });
    if (timedOut) toast('Time is up. Your notes were submitted.');
  },

  showReview(r) {
    // Who and when, like a patient card: the portrait, the name, then age and the day of the interview
    $('#review-title').textContent = r.patient_name || 'Your interview';
    const when = r.submitted_at ? new Date(r.submitted_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }) : '';
    $('#review-intro').textContent = [personMeta(r.patient_age, r.patient_gender), when && `Interview on ${when}`].filter(Boolean).join(' · ');
    setPortrait($('#rv-portrait'), r.face || caseFace(r.case_id, null, r.patient_age, r.patient_gender));
    $('#practise-again').onclick = () => this.openBriefing({ case_id: r.case_id });
    const teacher = $('#mine-verdict');
    teacher.classList.toggle('graded', Boolean(r.grade));
    teacher.replaceChildren(...(r.grade
      ? ['Grade from your teacher: ', el('strong', { text: String(r.grade) }), ' (1 = excellent, 5 = insufficient)']
      : ['Your teacher hasn’t reviewed it yet.']));
    $('#mine-feedback-wrap').hidden = !r.feedback;
    $('#mine-feedback').textContent = r.feedback || '';
    show('screen-review');
    Debrief.show(r);
  },
};

/* =========================================================================================
   the debrief: feedback on the interview, made after submitting (POST /api/debrief)
   Four parts, asked for at the same time; each shows when it arrives:
   diagnosis (the verdict), history (the checklist), talk (ratings, notes on the transcript),
   coach (what to work on, the patient's feedback out of role).
   Laid out like the teacher's Student responses: numbers on top, a list on the left, details on the right.
   ========================================================================================= */
const DEBRIEF_PARTS = ['diagnosis', 'history', 'talk', 'coach'];
const PART_NAMES = { diagnosis: 'the diagnosis', history: 'the checklist', talk: 'the notes on your interview', coach: 'the next steps' };
const VIEW_PART = { facts: 'history', talk: 'talk', comm: 'talk', dx: 'diagnosis', next: 'coach' };
const NOTE_KINDS = {
  strength: { label: 'Good', tone: 'ok' },
  improve: { label: 'Could be better', tone: 'warn' },
  jargon: { label: 'Could be better', tone: 'warn' },  // older feedback
  missed_cue: { label: 'Missed cue', tone: 'danger' },
  harmful: { label: 'Harmful', tone: 'danger' },
};
const DIAGNOSIS_VERDICTS = {
  correct: { label: 'Correct', tone: 'ok' },
  partly: { label: 'Partly right', tone: 'warn' },
  wrong: { label: 'Not right', tone: 'danger' },
  none: { label: 'No diagnosis', tone: 'none' },
};
const FOUND = {
  yes: { label: 'Found', tone: 'ok', mark: '✓', points: 1 },
  partly: { label: 'Partly', tone: 'warn', mark: '', points: 0.5 },
  no: { label: 'Missed', tone: 'none', mark: '', points: 0 },
};

/** History: 1 point per checklist item (half when only partly found). Communication: four areas, 1 to 5 each.
    The score is the average of the two percentages. */
function debriefScore(d) {
  const facts = d.facts || [];
  const comm = d.communication || [];
  const points = facts.reduce((sum, f) => sum + (FOUND[f.found] || FOUND.no).points, 0);
  const commPoints = comm.reduce((sum, c) => sum + c.score, 0);
  const history = facts.length ? Math.round((100 * points) / facts.length) : null;
  const talk = comm.length ? Math.round((100 * commPoints) / (comm.length * 5)) : null;
  return {
    points, total: facts.length, history, commPoints, commMax: comm.length * 5, talk,
    overall: history != null && talk != null ? Math.round((history + talk) / 2) : null,
  };
}

/** "2 of 18", or "2 of 18 · 1 partly". */
function factCount(facts) {
  const found = facts.filter((f) => f.found === 'yes').length;
  const partly = facts.filter((f) => f.found === 'partly').length;
  return { found, partly, total: facts.length, text: `${found} of ${facts.length}${partly ? ` · ${partly} partly` : ''}`,
    sentence: `${found} of ${facts.length} items came out${partly ? `, ${partly} more partly` : ''}` };
}

/** Red below 50, amber below 75, green from 75 (a score out of 100). */
function scoreTone(percent) {
  return percent >= 75 ? 'ok' : percent >= 50 ? 'warn' : 'danger';
}

function rateTone(score) {
  return score >= 4 ? 'ok' : score === 3 ? 'warn' : 'danger';
}

/** Grey shapes where a part will appear, laid out like the part itself. */
const SHIMMER_MS = 1500;  // styles.css .sk
const Skeleton = {
  // a negative delay from the page clock: every shape is at the same point of the sweep
  sync() { return `animation-delay:-${Math.round(performance.now() % SHIMMER_MS)}ms`; },
  line(width = 100, cls = '') { return el('i', { class: `sk sk-line ${cls}`, style: `width:${width}%;${this.sync()}` }); },
  dot(cls = '') { return el('i', { class: `sk sk-dot ${cls}`, style: this.sync() }); },
  box(cls) { return el('i', { class: `sk ${cls}`, style: this.sync() }); },
  rows(n, make) { return Array.from({ length: n }, (_, i) => make(i)); },
  wrap(...nodes) { return el('div', { class: 'sk-wrap', 'aria-hidden': 'true' }, ...nodes); },
  detail(view) {
    const widths = [92, 74, 86, 60, 80, 70, 88];
    const head = [this.line(30, 'sk-title'), this.line(70), this.line(45)];
    const body = {
      facts: () => [this.line(22, 'sk-group'), ...this.rows(6, (i) => el('div', { class: 'sk-row' }, this.dot(), el('div', {}, this.line(widths[i]), i % 2 ? this.line(55) : null)))],
      comm: () => this.rows(4, (i) => el('div', { class: 'sk-block' }, el('div', { class: 'sk-split' }, this.line(25), this.box('sk-pips')), this.line(widths[i]), this.line(widths[i + 2] - 20))),
      dx: () => [el('div', { class: 'sk-block' }, this.line(40), this.line(55)), this.line(95), this.line(90), this.line(60),
        ...this.rows(3, (i) => el('div', { class: 'sk-row' }, this.dot(), el('div', {}, this.line(widths[i]))))],
      next: () => this.rows(3, (i) => el('div', { class: 'sk-row sk-block' }, this.dot('sk-num'), el('div', {}, this.line(40, 'sk-title'), this.line(widths[i]), this.line(widths[i + 3]), this.line(50)))),
    }[view];
    return this.wrap(...head, ...(body ? body() : []));
  },
};

const Debrief = {
  ticket: 0,           // only the newest review may draw
  r: null,             // the submission
  d: {},               // the parts that have arrived, merged
  state: {},           // part -> 'loading' | 'done' | { message }
  empty: false,        // nothing was said: no feedback at all
  view: 'facts',

  show(r) {
    const ticket = ++this.ticket;
    this.r = r;
    const saved = r.debrief && Array.isArray(r.debrief.parts) ? r.debrief : null;  // older feedback is made again
    this.d = saved ? { ...saved } : {};
    this.view = 'facts';
    this.empty = Array.isArray(r.transcript) && !r.transcript.some((t) => t.role === 'student');
    this.state = {};
    DEBRIEF_PARTS.forEach((part) => { this.state[part] = (this.d.parts || []).includes(part) ? 'done' : 'loading'; });
    this.render();
    if (!this.empty && r.submission_id) DEBRIEF_PARTS.filter((p) => this.state[p] === 'loading').forEach((p) => this.load(p, ticket));
  },

  async load(part, ticket = this.ticket) {
    this.state[part] = 'loading';
    this.render();
    try {
      const saved = await api('/api/debrief', { method: 'POST', body: {
        submission_id: this.r.submission_id, part,
        student_name: this.r.student_name || Student.name() || storage('vip-student-name') || '' } });
      if (ticket !== this.ticket) return;
      const parts = new Set([...(this.d.parts || []), ...(saved.parts || []), part]);
      Object.assign(this.d, saved, { parts: [...parts] });
      this.state[part] = 'done';
      this.r.debrief = { ...this.d };  // the patient list's copy: opening the review again asks for nothing
    } catch (error) {
      if (ticket !== this.ticket) return;
      if (error.status === 422) this.empty = true;  // nothing to give feedback on
      else this.state[part] = { message: error.message };
    }
    this.render();
  },

  retry() {
    DEBRIEF_PARTS.filter((p) => typeof this.state[p] === 'object').forEach((p) => this.load(p));
  },

  done(part) {
    return this.state[part] === 'done';
  },

  turns() {
    return this.d.transcript || (this.r.transcript || []).filter((t) => String(t.text || '').trim());
  },

  firstName() {
    return this.d.case?.first_name || String(this.r.patient_name || '').split(' ')[0] || 'the patient';
  },

  select(view) {
    this.view = view;
    this.renderNav();
    this.renderDetail();
    $('#rv-detail').scrollTop = 0;
    if (matchMedia('(max-width: 900px)').matches) $('#rv-detail').scrollIntoView({ block: 'start' });  // one column: the detail is below the list
  },

  render() {
    $('#rv-empty').hidden = !this.empty;
    $('#rv-stats').hidden = this.empty;
    $('#rv-layout').hidden = this.empty;
    if (this.empty) {
      $('#rv-problem').hidden = true;
      const caseName = this.d.case?.diagnosis || this.r.correct_diagnosis || '';
      $('#rv-empty-text').textContent = `There is no feedback without a conversation. You wrote “${this.r.student_diagnosis || 'nothing'}”; the case was ${caseName}. Practise again and talk to ${this.firstName()}.`;
      return;
    }
    const failed = DEBRIEF_PARTS.filter((p) => typeof this.state[p] === 'object');
    $('#rv-problem').hidden = !failed.length;
    if (failed.length) {
      fill('#rv-problem', el('span', { text: `Couldn’t write ${failed.map((p) => PART_NAMES[p]).join(', ')}. ${this.state[failed[0]].message}` }),
        el('button', { class: 'btn btn-sm', type: 'button', text: 'Try again', onclick: () => this.retry() }));
    }
    this.renderStats();
    this.renderNav();
    this.renderDetail();
  },

  /** The score, coloured by how good it is; history as one mark per checklist item; communication as four
      rows of five. */
  renderStats() {
    const s = debriefScore(this.d);
    const scored = s.overall != null;
    $('#rv-score-card').dataset.tone = scored ? scoreTone(s.overall) : '';
    fill('#rv-score', scored ? [String(s.overall), el('small', { text: ' / 100' })] : Skeleton.box('sk-number'));
    fill('#rv-score-sub', scored ? `Average of history ${s.history}% and communication ${s.talk}%` : Skeleton.line(80));

    const facts = this.d.facts || [];
    const fc = factCount(facts);
    fill('#rv-facts', this.done('history') ? [String(fc.found), el('small', { text: ` of ${fc.total} found` })] : Skeleton.box('sk-number'));
    const groups = new Map();
    facts.forEach((f) => groups.set(f.label, [...(groups.get(f.label) || []), f]));
    fill('#rv-facts-strip', ...(this.done('history') ? [...groups].map(([label, items]) => el('div', { class: 'rv-area' },
      el('span', { text: label }),
      el('span', { class: 'rv-bars', role: 'img', 'aria-label': `${factCount(items).text} found` },
        ...items.map((f) => el('i', { class: f.found, title: `${(FOUND[f.found] || FOUND.no).label}: ${f.text}` }))),
      el('b', { text: `${items.filter((f) => f.found === 'yes').length}/${items.length}` })))
      : Skeleton.rows(5, (i) => el('div', { class: 'rv-area' }, Skeleton.line([60, 45, 70, 50, 55][i]), Skeleton.box('sk-pips')))));
    fill('#rv-facts-sub', this.done('history')
      ? [el('i', { class: 'rv-key-dot yes' }), 'found', el('i', { class: 'rv-key-dot partly' }), 'partly', el('i', { class: 'rv-key-dot no' }), 'missed']
      : null);

    fill('#rv-comm', this.done('talk') ? [String(s.commPoints), el('small', { text: ` of ${s.commMax} points` })] : Skeleton.box('sk-number'));
    fill('#rv-comm-areas', ...(this.done('talk') ? (this.d.communication || []).map((c) => el('div', { class: 'rv-area' },
      el('span', { text: c.label }),
      el('span', { class: `rv-pips ${rateTone(c.score)}`, role: 'img', 'aria-label': `${c.score} of 5` },
        ...[1, 2, 3, 4, 5].map((n) => el('i', { class: n <= c.score ? 'on' : '' }))),
      el('b', { text: `${c.score}/5` })))
      : Skeleton.rows(4, (i) => el('div', { class: 'rv-area' }, Skeleton.line([60, 45, 70, 50][i]), Skeleton.box('sk-pips')))));
  },

  renderNav() {
    const d = this.d;
    const s = debriefScore(d);
    const dx = d.diagnosis ? (DIAGNOSIS_VERDICTS[d.diagnosis.verdict] || DIAGNOSIS_VERDICTS.none) : null;
    const about = {  // before a part arrives
      facts: 'What came out, and what didn’t', talk: 'With notes on what you said', comm: 'Four areas, rated 1 to 5',
      dx: 'Yours against the case', next: 'What to do in your next interview',
    };
    const sub = {
      facts: factCount(d.facts || []).sentence,
      talk: `${(d.annotations || []).length} notes on what you said`,
      comm: `${s.commPoints} of ${s.commMax} points`,
      dx: dx ? `${dx.label}: ${d.case?.diagnosis || this.r.correct_diagnosis || ''}` : '',
      next: `${(d.next_time || []).length} actions for next time`,
    };
    $$('.rv-row').forEach((b) => {
      const view = b.dataset.rv;
      const ready = this.done(VIEW_PART[view]) || view === 'talk';
      b.setAttribute('aria-selected', String(view === this.view));
      b.tabIndex = view === this.view ? 0 : -1;
      fill(`#rv-sub-${view}`, this.done(VIEW_PART[view]) || view === 'talk' && this.turns().length ? (this.done('talk') || view !== 'talk' ? sub[view] : about.talk) : Skeleton.line(70));
      $(`#rv-count-${view}`).textContent = view === 'talk' && this.done('talk') ? String((d.annotations || []).length) : '';
      b.classList.toggle('waiting', !ready);
      b.setAttribute('aria-busy', String(!this.done(VIEW_PART[view])));
    });
  },

  renderDetail() {
    const part = VIEW_PART[this.view];
    if (this.view !== 'talk' && !this.done(part)) {
      const st = this.state[part];
      fill('#rv-detail', typeof st === 'object'
        ? el('div', { class: 'empty rv-wait' }, el('h2', { text: 'This part could not be written' }), el('p', { text: st.message }),
          el('button', { class: 'btn btn-sm', type: 'button', text: 'Try again', onclick: () => this.retry() }))
        : Skeleton.detail(this.view));
      return;
    }
    this[`view_${this.view}`]();
  },

  head(title, note, ...extra) {
    return el('div', { class: 'rv-head' }, el('div', {}, el('h2', { text: title }), note ? el('p', { text: note }) : null), ...extra);
  },

  /** What you said, and what to say instead: two plain lines. */
  swap(said, better) {
    return el('dl', { class: 'rv-swap' },
      said ? el('div', {}, el('dt', { text: 'You said' }), el('dd', { text: said })) : null,
      el('div', { class: 'better' }, el('dt', { text: 'Better' }), el('dd', { text: better })));
  },

  factRow(f, keys = new Set()) {
    const found = FOUND[f.found];
    return el('li', { class: `rv-fact ${f.found || ''}`, id: `fact-${f.id}` },
      el('span', { class: `fact-mark ${found ? found.tone : ''}`, 'aria-label': found ? found.label : '', text: found ? found.mark : '' }),
      el('div', {},
        el('p', {}, f.text, keys.has(f.id) ? el('span', { class: 'chip rv-key', text: 'Points to the diagnosis' }) : null),
        f.missing ? el('p', { class: 'rv-missing', text: `Not asked: ${f.missing}` }) : null,
        f.how_to_ask ? el('p', { class: 'rv-ask' }, el('span', { text: 'Ask ' }), `“${unquote(f.how_to_ask)}”`) : null));
  },

  view_facts() {
    const s = debriefScore(this.d);
    const keys = new Set((this.d.diagnosis?.clues || []).map((c) => c.id));
    const groups = new Map();
    (this.d.facts || []).forEach((f) => groups.set(f.label, [...(groups.get(f.label) || []), f]));
    fill('#rv-detail',
      this.head('History checklist', `${factCount(this.d.facts || []).sentence} (${s.history}% of the points). An item counts 1 point, half if it only partly came out. For each one you missed: a question that would have found it.`),
      ...[...groups].map(([label, items]) => el('section', { class: 'rv-group' },
        el('h3', {}, el('span', { text: label }), el('span', { class: 'rv-count', text: factCount(items).text })),
        el('ul', { class: 'rv-facts' }, ...items.map((f) => this.factRow(f, keys))))));
  },

  view_comm() {
    const s = debriefScore(this.d);
    fill('#rv-detail',
      this.head('Communication', `${s.commPoints} of ${s.commMax} points (${s.talk}%). Four areas from the simulated-patient feedback sheet, each rated 1 to 5.`),
      ...(this.d.communication || []).map((c) => el('section', { class: 'rv-rate' },
        el('div', { class: 'rv-rate-head' }, el('h3', { text: c.label }),
          el('span', { class: `rv-pips ${rateTone(c.score)}`, role: 'img', 'aria-label': `${c.score} of 5` },
            ...[1, 2, 3, 4, 5].map((n) => el('i', { class: n <= c.score ? 'on' : '' })), el('b', { text: `${c.score} / 5` }))),
        el('p', { class: 'rv-text', text: c.reason }),
        el('p', { class: 'rv-looks', text: `Looks for: ${c.looks_for}` }))));
  },

  view_dx() {
    const r = this.r;
    const dx = this.d.diagnosis || {};
    const verdict = DIAGNOSIS_VERDICTS[dx.verdict] || DIAGNOSIS_VERDICTS.none;
    const facts = new Map((this.d.facts || []).map((f) => [f.id, f]));
    fill('#rv-detail',
      this.head('Diagnosis', null, el('span', { class: `chip ${verdict.tone}`, text: verdict.label })),
      el('dl', { class: 'rv-swap rv-dx' },
        el('div', {}, el('dt', { text: 'You wrote' }), el('dd', { class: `tone-${verdict.tone}`, text: r.student_diagnosis || 'None given' })),
        el('div', {}, el('dt', { text: 'Case diagnosis' }), el('dd', { text: this.d.case?.diagnosis || r.correct_diagnosis || '—' }))),
      dx.note ? el('p', { class: 'rv-text', text: dx.note }) : null,
      (dx.clues || []).length ? el('div', { class: 'read-block' }, el('span', { text: 'What pointed to it' }),
        el('ul', { class: 'rv-facts' }, ...dx.clues.map((c) => this.factRow(facts.get(c.id) || { ...c, found: null })))) : null,
      r.symptoms || r.notes ? el('div', { class: 'read-block' }, el('span', { text: 'Your notes' }),
        el('p', { text: [r.symptoms, r.notes].filter(Boolean).join('\n') })) : null);
  },

  /** The action plan: what to do in the next interview, how, and how to tell it worked. */
  view_next() {
    const facts = new Map((this.d.facts || []).map((f) => [f.id, f]));
    const areas = new Map((this.d.communication || []).map((c) => [c.key, c.label]));
    fill('#rv-detail',
      this.head('Next steps', 'Action items for your next interview, most important first.'),
      el('ol', { class: 'rv-plan' }, ...(this.d.next_time || []).map((n, i) => {
        const covers = (n.covers || []).filter((id) => facts.has(id));
        const tags = [
          covers.length ? `Finds ${covers.length} missed checklist ${covers.length === 1 ? 'item' : 'items'}` : '',
          n.area && areas.has(n.area) ? `Communication: ${areas.get(n.area)}` : '',
        ].filter(Boolean);
        return el('li', {},
          el('span', { class: 'rv-num', text: String(i + 1) }),
          el('div', {},
            el('h3', { text: n.action || n.title }),
            n.why ? el('p', { class: 'rv-text', text: n.why }) : null,
            n.done_when ? el('p', { class: 'rv-done' }, el('span', { text: 'Done when' }), n.done_when) : null,
            tags.length ? el('div', { class: 'chips' }, ...tags.map((t) => el('span', { class: 'chip', text: t }))) : null));
      })));
  },

  /** The whole interview in order. A noted sentence is highlighted and numbered; its note sits under it.
      The numbers at the top jump to each note. */
  view_talk() {
    const turns = this.turns();
    const notes = this.done('talk') ? (this.d.annotations || []).map((a, i) => ({ ...a, n: i + 1 })) : [];
    const byTurn = new Map();
    notes.forEach((a) => byTurn.set(a.turn, [...(byTurn.get(a.turn) || []), a]));
    const first = this.firstName();
    const jump = notes.length ? el('div', { class: 'rv-jump' },
      el('span', { text: 'Go to note' }),
      ...notes.map((a) => el('button', { type: 'button', class: `rv-jump-n ${(NOTE_KINDS[a.kind] || NOTE_KINDS.improve).tone}`,
        text: String(a.n), title: (NOTE_KINDS[a.kind] || NOTE_KINDS.improve).label, onclick: () => this.point($(`#note-${a.n}`)) }))) : null;
    const jumpWait = this.state.talk === 'loading'
      ? el('div', { class: 'rv-jump', 'aria-hidden': 'true' }, el('span', { text: 'Notes' }), ...Skeleton.rows(5, () => Skeleton.dot('sk-chip'))) : null;
    fill('#rv-detail',
      this.head('Your interview', this.done('talk')
        ? 'The whole conversation. Red: a missed cue or something harmful · amber: could be better · green: good.'
        : 'The whole conversation. The notes on it are being written.'),
      jump || jumpWait,
      el('ol', { class: 'rv-script' }, ...turns.map((t, i) => {
        const ns = byTurn.get(i) || [];
        return el('li', { class: `line rv-line ${t.role}`, id: `turn-${i}` },
          el('b', { text: t.role === 'student' ? 'You' : first }),
          el('p', {}, highlight(t.text, ns)),
          ...ns.map((a) => {
            const kind = NOTE_KINDS[a.kind] || NOTE_KINDS.improve;
            return el('div', { class: `rv-note ${kind.tone}`, id: `note-${a.n}` },
              el('p', { class: 'rv-note-kind' }, el('span', { class: 'rv-note-n', text: String(a.n) }), kind.label),
              el('p', { text: a.note }),
              a.better ? this.swap(a.quote || t.text, unquote(a.better)) : null);
          }));
      })));
  },

  /** Open the interview at one turn and point at it. */
  goTurn(index) {
    this.select('talk');
    this.point($(`#turn-${index}`));
  },

  point(node) {
    if (!node) return;
    node.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    node.classList.remove('flash');
    void node.offsetWidth;
    node.classList.add('flash');
  },
};

/** Replace a region's content; parts that have nothing to show (null) are left out. */
function fill(selector, ...nodes) {
  $(selector).replaceChildren(...nodes.flat(2).filter((node) => node != null && node !== ''));
}

function unquote(text) {
  return String(text || '').trim().replace(/^["“„']+|["”“']+$/g, '');
}

/** The turn's text with each noted phrase marked in its note's colour. */
function highlight(text, notes) {
  const marks = notes
    .map((a) => ({ a, at: a.quote ? text.toLowerCase().indexOf(a.quote.toLowerCase()) : -1 }))
    .filter((m) => m.at >= 0)
    .sort((x, y) => x.at - y.at);
  const parts = [];
  let pos = 0;
  for (const { a, at } of marks) {
    if (at < pos) continue;
    const tone = (NOTE_KINDS[a.kind] || NOTE_KINDS.improve).tone;
    parts.push(text.slice(pos, at), el('mark', { class: tone, text: text.slice(at, at + a.quote.length) }), a.n ? el('sup', { class: tone, text: String(a.n) }) : null);
    pos = at + a.quote.length;
  }
  parts.push(text.slice(pos));
  return parts;
}

/* =========================================================================================
   the consultation: the patient (Unreal video or voice only), the conversation, notes
   ========================================================================================= */
// ElevenLabs browser SDK, loaded on demand (pinned version).
const ELEVENLABS_CLIENT_URL = 'https://cdn.jsdelivr.net/npm/@elevenlabs/client@1.36.1/+esm';
const PATIENT_AUDIO_RATE = 24000;   // the agent's output: mono 16-bit PCM (pcm_24000, configure_agent.py)
const INTERVIEW_SECONDS = 600;
const FACE_SWITCH_MS = 1500;        // Unreal's time to change the face after a case is sent
const FIRST_FRAME_MS = 7000;        // no picture by then: voice only
const STALL_MS = 4000;              // picture stopped: voice only until it comes back
const LOOK_YAW = 70;                // how far the doctor can turn left/right (degrees)
const LOOK_PITCH_UP = 25;
const LOOK_PITCH_DOWN = 30;
const LOOK_DEG_PER_PX = 0.12;
const CAPTION_LINES = 2;            // captions show only the newest lines
const CAPTION_FADE_MS = 6000;       // and fade out once nobody has spoken for this long
const UNREAL_SPEECH_DELAY_MS = 150; // Unreal plays the voice 0.12 s after it arrives (lip sync), plus the socket
const BROWSER_SPEECH_DELAY_MS = 40; // the browser's own playback buffer
// With Unreal connected the browser holds the voice back by the difference, so voice and lips line up as they did
// when Unreal played the voice itself (its 0.12 s lead gives the face solver time). A DelayNode in the SDK's output.
const LIP_SYNC_DELAY_MS = UNREAL_SPEECH_DELAY_MS - BROWSER_SPEECH_DELAY_MS;
const SPEECH_GAP_MS = 1500;         // a pause in the audio up to this long is still the same reply
const WORDS_LATE_MS = 1500;         // words whose timings never came are shown this long after the audio
const TEXT_WITHOUT_AUDIO_MS = 1500; // a reply whose audio never comes (typed or muted) is shown after this

// Where the patient's voice plays while a MetaHuman is connected. "browser" (default): here, where the browser's
// echo cancellation removes it from the microphone; Unreal only moves the lips (audio sent with audible: false).
// "unreal" (?voice=unreal): through Unreal. The browser cannot cancel that sound, so on speakers the microphone
// hears the patient and she interrupts herself mid-sentence: only with headphones on that machine.
const PAGE_PARAMS = new URLSearchParams(location.search);
const DIRECT_CASE = /^case-[0-9]{3,}$/.test(PAGE_PARAMS.get('case') || '') ? PAGE_PARAMS.get('case') : null;
const VOICE_IN_BROWSER = PAGE_PARAMS.get('voice') !== 'unreal';

/** Voice server WebSocket address: same host over HTTPS (tailscale serve maps /ws), else port 8787. */
function wsUrl(path) {
  return location.protocol === 'https:' ? `wss://${location.host}${path}` : `ws://${location.hostname}:8787${path}`;
}

const STATE_LABELS = {
  connecting: 'Connecting…', ready: 'Ready', listening: 'Listening', thinking: 'Thinking…',
  speaking: 'Patient speaking', offline: 'Not available', ended: 'Interview ended',
};

const Consult = {
  active: false,
  caseId: null,
  info: null,
  start: null,             // /api/start result
  transcript: [],          // [{role: 'student'|'patient', text}]
  conversation: null,      // ElevenLabs session
  stage: null,             // /ws/stage: audio and state to Unreal, Unreal client count back
  video: null,             // /ws/video: JPEG frames of the patient
  unreal: 0,
  expired: false,          // the ten minutes are over
  submitting: false,
  loadedAt: 0,
  lastFrame: 0,
  watchdog: null,
  speech: null,            // the patient's current spoken line: see speechLine()
  playhead: 0,             // when the audio received so far finishes playing (performance.now() ms)
  pendingAlignment: null,  // character timings that arrived just before their audio chunk
  captionTimers: [],
  captionFade: null,
  timing: { textAfterAudioMs: null, alignedTurns: 0, plainTurns: 0 },

  enter(caseId, info) {
    this.teardown();
    this.active = true;
    this.expired = false;
    this.submitting = false;
    this.caseId = caseId;
    this.info = info;
    this.start = null;
    this.transcript = [];
    this.resetSpeech();
    this.look.yaw = 0;
    this.look.pitch = 0;
    this.look.hinted = false;
    $('#screen-consult').dataset.look = 'off';
    this.setUiHidden(false);
    this.unreal = 0;
    this.loadedAt = 0;
    this.lastFrame = 0;
    const face = caseFace(caseId, info.character_id, info.age, info.gender);
    [$('#stage-portrait'), $('#consult-portrait')].forEach((node) => setPortrait(node, face));
    $('#consult-name').textContent = info.name;
    $('#consult-meta').textContent = personMeta(info.age, info.gender);
    $('#captions').replaceChildren();
    $('#notes-form').reset();
    $('#interview-timer').textContent = clock(INTERVIEW_SECONDS);
    $('#interview-timer-wrap').classList.remove('low');
    this.setNotes(window.innerWidth > 900);
    this.setTalkEnabled(false);
    this.note('');
    show('screen-consult');
    if (new URLSearchParams(location.search).has('debug')) Debug.toggle(true);
    this.setStage('connecting', `Bringing in ${info.name.split(' ')[0]}…`, 'Preparing the consultation room');
    this.setState('connecting');
    this.openStage();
    this.openVideo();
    this.watchdog = setInterval(() => this.checkPicture(), 1000);
    this.load(true);
  },

  async load(first = false) {
    $('#retry-button').hidden = true;
    $('#stage-error').hidden = true;
    this.setStage('connecting', `Bringing in ${this.info.name.split(' ')[0]}…`, 'Preparing the consultation room');
    this.setState('connecting');
    try {
      this.start = await api('/api/start', { method: 'POST', body: { case_id: this.caseId } });
    } catch (error) {
      if (!this.active) return;
      this.setStage('offline', 'The patient couldn’t be loaded', 'Consultation room unavailable');
      $('#stage-error').textContent = error.message;
      $('#stage-error').hidden = false;
      $('#retry-button').hidden = false;
      this.setTalkEnabled(false);
      this.setState('offline');
      return;
    }
    if (!this.active) return;
    this.loadedAt = performance.now();
    this.lastFrame = 0;
    this.decideStage();
    this.prepareTalking();
    if (first || !Timers.handle) {
      Timers.run(INTERVIEW_SECONDS, (left) => {
        $('#interview-timer').textContent = clock(left);
        $('#interview-timer-wrap').classList.toggle('low', left <= 60);
      }, () => this.timeUp());
    }
  },

  /* ---------- the picture: Unreal video when it is there, voice only otherwise ---------- */
  setStage(mode, title, note) {
    $('#stage').dataset.mode = mode;
    if (title) $('#stage-title').textContent = title;
    if (note) $('#stage-note').textContent = note;
  },

  decideStage() {
    if (!this.loadedAt) return;
    const mode = $('#stage').dataset.mode;
    if (this.unreal > 0) {
      if (mode !== 'video') this.setStage('connecting', this.info.name, 'Waiting for the 3D patient…');
    } else {
      this.setStage('voice', this.info.name, '3D view offline · voice only');
    }
  },

  checkPicture() {
    if (!this.active || !this.loadedAt) return;
    const now = performance.now();
    const mode = $('#stage').dataset.mode;
    if (mode === 'connecting' && now - this.loadedAt > FIRST_FRAME_MS) {
      this.setStage('voice', this.info.name, '3D view not responding · voice only');
    } else if (mode === 'video' && now - this.lastFrame > STALL_MS) {
      this.setStage('voice', this.info.name, '3D view paused · voice only');
    }
  },

  openVideo() {
    const canvas = $('#stage-video');
    const paint = canvas.getContext('2d');
    let newest = null;
    let drawing = false;
    const draw = async () => {
      if (drawing || !newest) return;
      drawing = true;
      const blob = newest;
      newest = null;
      try {
        const picture = await createImageBitmap(blob);
        if (this.active && this.loadedAt && performance.now() - this.loadedAt > FACE_SWITCH_MS) {
          if (canvas.width !== picture.width || canvas.height !== picture.height) {
            canvas.width = picture.width;
            canvas.height = picture.height;
          }
          paint.drawImage(picture, 0, 0);
          this.lastFrame = performance.now();
          if ($('#stage').dataset.mode !== 'video' && $('#stage').dataset.mode !== 'offline') {
            this.setStage('video');
            this.hintLook();
          }
        }
        picture.close();
      } catch { /* a broken frame: wait for the next one */ }
      drawing = false;
      draw();
    };
    const connect = () => {
      if (!this.active) return;
      let socket;
      try { socket = new WebSocket(wsUrl('/ws/video')); } catch { return; }
      this.video = socket;
      socket.binaryType = 'blob';
      socket.onmessage = (event) => { newest = event.data; draw(); };
      socket.onclose = () => {
        if (this.video !== socket) return;   // closed on purpose
        this.video = null;
        setTimeout(connect, 2500);
      };
    };
    paint.clearRect(0, 0, canvas.width, canvas.height);
    connect();
  },

  openStage() {
    const connect = () => {
      if (!this.active) return;
      let socket;
      try { socket = new WebSocket(wsUrl('/ws/stage')); } catch { return; }
      this.stage = socket;
      socket.onmessage = (event) => {
        let message;
        try { message = JSON.parse(event.data); } catch { return; }
        if (message.type === 'face') Debug.onFace(message);
        else if (message.type === 'status') {
          this.unreal = message.unreal || 0;
          this.route();
          if (this.unreal === 0 && $('#stage').dataset.mode !== 'offline') this.decideStage();
          else if (this.unreal > 0 && $('#stage').dataset.mode === 'voice') this.loadedAt = performance.now() - FACE_SWITCH_MS;
        }
      };
      socket.onclose = () => {
        if (this.stage !== socket) return;
        this.stage = null;
        this.unreal = 0;
        this.route();
        if ($('#stage').dataset.mode !== 'offline') this.decideStage();
        setTimeout(connect, 2500);
      };
    };
    connect();
  },

  toStage(message) {
    if (this.stage && this.stage.readyState === WebSocket.OPEN) this.stage.send(JSON.stringify(message));
  },

  /** The browser plays the voice, held back for the lips while Unreal is connected; with ?voice=unreal and Unreal
   *  connected, Unreal plays it and the browser stays silent. */
  route() {
    if (this.conversation) {
      const viaUnreal = this.unreal > 0 && !VOICE_IN_BROWSER;
      try { this.conversation.setVolume({ volume: viaUnreal ? 0 : 1 }); } catch { /* not ready yet */ }
      this.delayVoice(this.unreal > 0 ? LIP_SYNC_DELAY_MS : 0);
    }
  },

  /** Puts a DelayNode between the SDK's output gain and its analyser (MediaDeviceOutput in @elevenlabs/client
   *  1.36.1, not public API: if its shape changes the voice simply plays without the delay). */
  delayVoice(ms) {
    const out = this.conversation && this.conversation.output;
    if (!out || !out.context || !out.gain || !out.analyser) return;
    try {
      if (!out.vipDelay) {
        const delay = out.context.createDelay(1);
        out.gain.disconnect(out.analyser);
        out.gain.connect(delay);
        delay.connect(out.analyser);
        out.vipDelay = delay;
      }
      out.vipDelay.delayTime.setTargetAtTime(ms / 1000, out.context.currentTime, 0.02);
    } catch (error) {
      console.warn('Could not delay the voice for lip sync:', error);
    }
  },

  /* ---------- looking around: drag on the picture moves Unreal's camera ---------- */
  look: { yaw: 0, pitch: 0, sent: 0, timer: null, drag: null, hinted: false },

  setLook(yaw, pitch) {
    this.look.yaw = Math.max(-LOOK_YAW, Math.min(LOOK_YAW, yaw));
    this.look.pitch = Math.max(-LOOK_PITCH_DOWN, Math.min(LOOK_PITCH_UP, pitch));
    if (this.look.timer) return;
    const wait = Math.max(0, 33 - (performance.now() - this.look.sent));
    this.look.timer = setTimeout(() => {
      this.look.timer = null;
      this.look.sent = performance.now();
      this.toStage({ type: 'camera', yaw: Math.round(this.look.yaw * 10) / 10, pitch: Math.round(this.look.pitch * 10) / 10 });
    }, wait);
  },

  resetLook() { this.setLook(0, 0); },

  wireLook() {
    const stage = $('#stage');
    stage.addEventListener('pointerdown', (event) => {
      if (event.button !== 0 || $('#stage').dataset.mode !== 'video') return;
      this.look.drag = { x: event.clientX, y: event.clientY, yaw: this.look.yaw, pitch: this.look.pitch };
      stage.setPointerCapture(event.pointerId);
      $('#screen-consult').classList.add('looking');
    });
    stage.addEventListener('pointermove', (event) => {
      const drag = this.look.drag;
      if (!drag) return;
      // drag the room: moving the mouse left turns the view right, like grabbing the scene
      this.setLook(drag.yaw - (event.clientX - drag.x) * LOOK_DEG_PER_PX, drag.pitch + (event.clientY - drag.y) * LOOK_DEG_PER_PX);
    });
    const stop = () => {
      this.look.drag = null;
      $('#screen-consult').classList.remove('looking');
    };
    stage.addEventListener('pointerup', stop);
    stage.addEventListener('pointercancel', stop);
    stage.addEventListener('dblclick', () => this.resetLook());
  },

  hintLook() {
    if (this.look.hinted) return;
    this.look.hinted = true;
    $('#screen-consult').dataset.look = 'on';
    $('#look-hint').classList.add('show');
    setTimeout(() => $('#look-hint').classList.remove('show'), 4500);
  },

  /* ---------- hiding the controls (H): only the patient for recordings ---------- */
  setUiHidden(on) {
    $('#screen-consult').classList.toggle('ui-hidden', on);
    const button = $('#hide-ui-button');
    button.title = on ? 'Show controls (H)' : 'Hide controls (H)';
    button.setAttribute('aria-label', on ? 'Show controls' : 'Hide controls');
    if (on) document.activeElement?.blur?.();
  },

  /* ---------- the conversation ---------- */
  voiceAvailable() {
    return Boolean(this.start && this.start.agent_id && window.isSecureContext);
  },

  /** The talk controls work only once the patient is loaded. */
  setTalkEnabled(on) {
    $('#mic-button').disabled = !on;
  },

  prepareTalking() {
    if (!this.voiceAvailable()) {
      this.setTalkEnabled(false);
      this.note(this.start?.voice_error
        ? 'Voice setup problem: ' + this.start.voice_error
        : window.isSecureContext
          ? 'Voice isn’t set up on this computer, so the interview can’t start. Please tell your teacher.'
          : 'The microphone needs a secure (https) address.', true);
      this.setState('offline');
      return;
    }
    if (this.start.voice_error) this.note('Voice setup problem: ' + this.start.voice_error, true);
    this.setTalkEnabled(true);
    this.setState('ready');
  },

  setState(state) {
    $('#screen-consult').dataset.state = state;
    let label = STATE_LABELS[state] || state;
    if (state === 'ready') label = 'Ready · press Start talking';
    if (state === 'offline' && this.start) label = 'Voice not available';
    $('#status-label').textContent = label;
    const live = Boolean(this.conversation);
    $('#mic-button').classList.toggle('live', live);
    $('#mic-label').textContent = state === 'connecting' && !this.start ? 'Start talking'
      : live ? 'End conversation' : (state === 'connecting' ? 'Connecting…' : 'Start talking');
  },

  note(text, isError = false) {
    $('#dock-note').textContent = text;
    $('#dock-note').classList.toggle('error', isError);
  },

  setNotes(open, focus = false) {
    $('#screen-consult').classList.toggle('notes-open', open);
    $('#notes-panel').inert = !open;
    $('#notes-toggle').setAttribute('aria-pressed', String(open));
    $('#notes-toggle').textContent = open ? 'Hide notes' : 'Show notes';
    if (open && focus) setTimeout(() => $('#student-diagnosis').focus({ preventScroll: true }), 300);
  },

  addLine(role, text) {
    const clean = String(text || '').trim();
    if (!clean) return;
    const entry = { role, text: clean };
    const speech = this.speech;
    if (speech && !speech.ended && !speech.entry.shown) {
      // the reply to this line arrived first (speculative turn): keep the order of the talk
      this.transcript.splice(this.transcript.indexOf(speech.entry), 0, entry);
    } else {
      this.transcript.push(entry);
      // a "mhm" while the patient keeps talking does not end the patient's line
      if (speech && !this.stillPlaying(speech)) this.finishSpeech(speech);
    }
    this.renderCaptions();
  },

  /* ---------- captions: the newest two lines; the patient's words appear as they are spoken ---------- */
  captionNodes: new WeakMap(),   // transcript entry -> its line on screen (updated in place, so it does not flicker)

  renderCaptions() {
    const name = this.info.name.split(' ')[0];
    const shown = (line) => (line.shown ?? line.text).trim();
    const recent = this.transcript.filter((line) => !line.gone && shown(line)).slice(-CAPTION_LINES);
    const box = $('#captions');
    const nodes = recent.map((line) => {
      let node = this.captionNodes.get(line);
      if (!node) {
        node = el('div', { class: 'caption ' + line.role }, el('b', { text: line.role === 'patient' ? name : 'You' }), el('div', { class: 'caption-text' }, el('span', {})));
        this.captionNodes.set(line, node);
      }
      const words = $('span', node);
      if (words.textContent !== shown(line)) words.textContent = shown(line);
      node.classList.toggle('rolling', Boolean(line.rolling));
      return node;
    });
    if (nodes.length !== box.children.length || nodes.some((node, i) => node !== box.children[i])) box.replaceChildren(...nodes);
    box.classList.remove('faded');
    clearTimeout(this.captionFade);
    const fade = () => {
      if ($('#screen-consult').dataset.state === 'speaking') this.captionFade = setTimeout(fade, 1000);
      else {
        box.classList.add('faded');
        recent.forEach((line) => { if (line !== this.speech?.entry || this.speech.ended) line.gone = true; });   // old lines do not come back
      }
    };
    this.captionFade = setTimeout(fade, CAPTION_FADE_MS);
  },

  later(fn, ms) {
    this.captionTimers.push(setTimeout(fn, Math.max(0, ms)));
  },

  resetSpeech() {
    this.captionTimers.forEach(clearTimeout);
    this.captionTimers = [];
    clearTimeout(this.captionFade);
    this.speech = null;
    this.playhead = 0;
    this.pendingAlignment = null;
  },

  speechDelay() {
    return this.unreal > 0 ? UNREAL_SPEECH_DELAY_MS : BROWSER_SPEECH_DELAY_MS;  // either way the voice waits for the lips
  },

  stillPlaying(speech) {
    return speech.heard && !speech.ended && performance.now() < this.playhead + this.speechDelay();
  },

  /** The patient's line for the reply being spoken now (a new one once the last reply has finished). */
  speechLine() {
    const last = this.speech;
    // a short break in the audio (slow network) is still the same reply
    if (last && !last.ended && last.quietAt && performance.now() - last.quietAt > SPEECH_GAP_MS) this.finishSpeech(last);
    if (!last || last.ended) {
      const entry = { role: 'patient', text: '', shown: '' };
      this.transcript.push(entry);
      this.speech = {
        entry, aligned: false, heard: false, ended: false, cut: false, quietAt: 0, inTag: false,
        replies: new Map(),        // event id -> text: a filler ("Hm...") and the reply after it share a line
        full: '', spoken: '', firstAt: 0,
      };
    }
    return this.speech;
  },

  /** The reply was spoken to its end: whatever its timings missed is shown now. */
  finishSpeech(speech) {
    speech.ended = true;
    if (!speech.cut && speech.full && speech.heard) this.reveal(speech);
  },

  /** A chunk of the patient's voice: it plays after the chunks before it, so its words are shown then. */
  heardAudio(pcm) {
    const now = performance.now();
    const bytes = Math.floor(pcm.length * 3 / 4) - (pcm.endsWith('==') ? 2 : pcm.endsWith('=') ? 1 : 0);
    const ms = bytes / 2 / PATIENT_AUDIO_RATE * 1000;
    const speech = this.speechLine();
    speech.quietAt = 0;
    if (this.playhead < now) this.playhead = now;
    const start = this.playhead + this.speechDelay();
    this.playhead += ms;
    const alignment = this.pendingAlignment;
    this.pendingAlignment = null;
    if (!speech.heard) {
      speech.heard = true;
      speech.firstAt = start;
      if (speech.full && !speech.aligned && !alignment) this.later(() => this.reveal(speech), start - now);
    }
    if (alignment) this.scheduleWords(speech, alignment, start - now);
    // all audio so far has played: words without timings must not stay missing
    const end = this.playhead;
    this.later(() => {
      if (this.playhead === end && speech.full && !speech.cut && !speech.ended) this.reveal(speech);
    }, end + this.speechDelay() + WORDS_LATE_MS - now);
  },

  /** ElevenLabs' character timings for one audio chunk: reveal the words one by one. */
  scheduleWords(speech, alignment, offset) {
    const chars = alignment.chars || alignment.characters || [];
    const starts = alignment.char_start_times_ms
      || (alignment.character_start_times_seconds || []).map((seconds) => seconds * 1000);
    if (!chars.length) return;
    if (!speech.aligned) {
      speech.aligned = true;
      speech.entry.rolling = true;
      this.timing.alignedTurns += 1;
    }
    let word = '';
    let at = 0;
    const flush = (text, time) => {
      if (!text) return;
      this.later(() => {
        speech.spoken += text;
        this.showSpoken(speech);
      }, offset + time);
    };
    chars.forEach((ch, index) => {
      // the timings include the voice's audio tags, such as [sighs]; a tag can run over two chunks
      if (ch === '[') speech.inTag = true;
      if (!speech.inTag) {
        if (!word) at = starts[index] ?? at;
        word += ch;
        if (/\s/.test(ch)) { flush(word, at); word = ''; }
      }
      if (ch === ']') speech.inTag = false;
    });
    flush(word, at);
  },

  /** The words spoken so far, taken from the reply's own text where it matches (spacing is exact there). */
  showSpoken(speech) {
    const spoken = speech.spoken.replace(/\s+/g, ' ').trim();
    let shown = spoken;
    const bare = spoken.replace(/\s/g, '');
    if (speech.full.replace(/\s/g, '').startsWith(bare)) {
      let end = 0;
      for (let left = bare.length; left > 0; end += 1) if (!/\s/.test(speech.full[end])) left -= 1;
      shown = speech.full.slice(0, end);
    }
    speech.entry.gone = false;
    if (!speech.full || !speech.entry.shown.startsWith(shown)) speech.entry.shown = shown;   // never take words back
    if (!speech.full) speech.entry.text = shown;
    this.renderCaptions();
  },

  reveal(speech) {
    const text = speech.full || speech.entry.text;
    if (!text || speech.entry.shown === text) return;
    speech.entry.gone = false;
    speech.entry.shown = text;
    this.renderCaptions();
  },

  /** The text of a patient reply (ElevenLabs' agent_response); the same event id again replaces it. */
  patientSaid(text, eventId) {
    const clean = String(text || '').trim();
    if (!clean) return;
    let speech = this.speech;
    const known = speech && speech.replies.has(eventId);
    // text can arrive after its audio, even after the audio ended, but never for a line the student has answered
    const answered = speech && this.transcript.indexOf(speech.entry) < this.transcript.length - 1 && !this.stillPlaying(speech);
    const waiting = speech && !speech.full && !(answered && speech.ended);
    if (!known && !waiting) speech = this.speechLine();
    speech.replies.set(eventId ?? speech.replies.size, clean);
    speech.full = [...speech.replies.values()].join(' ');
    if (speech.cut) { this.cutText(speech); return; }
    speech.entry.text = speech.full;
    if (speech.heard) this.timing.textAfterAudioMs = Math.round(performance.now() - speech.firstAt);
    if (speech.aligned) {                             // the words appear as they are spoken
      if (speech.ended) this.reveal(speech);
      else if (speech.spoken) this.showSpoken(speech);
      return;
    }
    this.timing.plainTurns += 1;
    if (speech.heard) this.later(() => this.reveal(speech), speech.firstAt - performance.now());
    else this.later(() => { if (!speech.heard && !speech.entry.shown) this.reveal(speech); }, TEXT_WITHOUT_AUDIO_MS);
  },

  /** What ElevenLabs says the patient really said before the student interrupted. */
  patientCorrected({ corrected_agent_response: text, event_id: eventId } = {}) {
    const speech = this.speech;
    if (!speech || !speech.cut || (speech.replies.size && !speech.replies.has(eventId))) return;
    const others = [...speech.replies].filter(([id]) => id !== eventId).map(([, reply]) => reply);
    speech.entry.text = [...others, String(text || '').trim()].filter(Boolean).join(' ');
    speech.corrected = true;
    if (speech.entry.shown && !speech.aligned) speech.entry.shown = speech.entry.text;
    this.renderCaptions();
  },

  /** An interrupted line keeps only what was heard. */
  cutText(speech) {
    if (speech.corrected) return;
    const heard = speech.entry.shown.replace(/…$/, '').trim();
    speech.entry.text = heard && (!speech.full || heard.length < speech.full.length) ? heard + '…' : heard;
    if (heard) speech.entry.shown = speech.entry.text;
  },

  /** The student talked over the patient, or ended the conversation: unspoken words are not shown. */
  interrupted() {
    this.captionTimers.forEach(clearTimeout);
    this.captionTimers = [];
    this.pendingAlignment = null;
    const speech = this.speech;
    if (speech && !speech.ended) {
      const all = speech.heard && !this.stillPlaying(speech);
      if (all) this.finishSpeech(speech);
      else {
        speech.ended = true;
        speech.cut = true;
        if (!speech.aligned && speech.heard && performance.now() >= speech.firstAt) this.reveal(speech);
        this.cutText(speech);
      }
      this.renderCaptions();
    }
    this.playhead = 0;
  },

  cleanTranscript() {
    return this.transcript.filter((line) => line.text).map(({ role, text }) => ({ role, text }));
  },

  historyForEngine() {
    return this.cleanTranscript().map((line) => ({ role: line.role === 'patient' ? 'assistant' : 'user', content: line.text }));
  },

  async toggleVoice() {
    if (this.conversation) await this.endVoice();
    else await this.startVoice();
  },

  async startVoice() {
    if (!this.voiceAvailable() || this.conversation) return;
    $('#mic-button').disabled = true;
    this.note('');
    this.setState('connecting');
    $('#mic-label').textContent = 'Connecting…';
    try {
      const { Conversation } = await import(ELEVENLABS_CLIENT_URL);
      const options = {
        agentId: this.start.agent_id,
        // WebSocket mode delivers the patient's raw PCM in onAudio, which goes on to Unreal.
        connectionType: 'websocket',
        // Captions show what the patient says, not the voice's audio tags such as [sighs]
        stripAudioTags: true,
        onAudio: (pcm) => {
          this.toStage({ type: 'audio', sample_rate: PATIENT_AUDIO_RATE, pcm_b64: pcm, audible: !VOICE_IN_BROWSER });
          this.heardAudio(pcm);
        },
        // Character timings arrive just before their audio chunk (when the agent sends them)
        onAudioAlignment: (alignment) => { this.pendingAlignment = alignment; },
        // Barge-in: the student talked over the patient. The SDK stops the browser audio; Unreal stops too.
        onInterruption: () => {
          this.toStage({ type: 'interrupt' });
          this.interrupted();
          this.setState('listening');
        },
        onAgentResponseCorrection: (correction) => this.patientCorrected(correction),
        onConnect: () => {
          this.toStage({ type: 'state', state: 'listening' });
          this.setState('listening');
        },
        onDisconnect: () => {
          this.conversation = null;
          this.interrupted();
          this.toStage({ type: 'state', state: 'idle' });
          if (this.active) this.setState('ready');
        },
        onModeChange: ({ mode }) => {
          if (mode === 'speaking') this.setState('speaking');
          else {
            if (this.speech && this.speech.heard) this.speech.quietAt = performance.now();
            this.toStage({ type: 'state', state: 'listening' });
            this.setState('listening');
          }
        },
        onMessage: (payload) => {
          const fromPatient = payload.role ? payload.role === 'agent' : payload.source === 'ai';
          if (fromPatient) {
            this.patientSaid(payload.message, payload.event_id);
          } else {
            this.addLine('student', payload.message);
            this.setState('thinking');
            // The desktop app's agent talks to OpenAI directly: report the turn so the face reacts
            if (this.start.signed) api('/api/director', { method: 'POST', body: { messages: this.historyForEngine() } }).catch(() => {});
          }
        },
        onError: (message) => this.note(String(message || 'The voice connection had a problem.'), true),
      };
      this.conversation = await this.startSession(Conversation, options);
      this.route();
      this.setState('listening');
    } catch (error) {
      this.conversation = null;
      const name = error && error.name;
      if (name === 'NotAllowedError' || name === 'NotFoundError') {
        this.note(name === 'NotAllowedError'
          ? 'Microphone access is blocked. Allow it in the browser, then press Start talking.'
          : 'No microphone found. Connect one, then press Start talking.', true);
      } else {
        this.note('The voice connection could not start: ' + (error && error.message ? error.message : error), true);
      }
      this.setState('ready');
    } finally {
      $('#mic-button').disabled = !this.voiceAvailable();
    }
  },

  /** One ElevenLabs voice per patient (POST /case: engine/voices.py) as a TTS override. An agent that does
   *  not allow the override closes the session: then start once more with the agent's own voice. */
  async startSession(Conversation, options) {
    const voice = this.start && this.start.voice;
    if (!voice) return Conversation.startSession(options);
    try {
      return await Conversation.startSession({
        ...options, overrides: { tts: { voiceId: voice.voice_id, stability: voice.stability } },
      });
    } catch (error) {
      const name = error && error.name;
      const reason = String((error && (error.closeReason || error.message)) || error);
      if (name === 'NotAllowedError' || name === 'NotFoundError' || !/override|not allowed/i.test(reason)) throw error;
      console.warn('ElevenLabs refused the per-patient voice, using the agent voice:', reason);
      return Conversation.startSession(options);
    }
  },

  async endVoice() {
    const session = this.conversation;
    this.conversation = null;
    this.interrupted();
    if (session) {
      try { await session.endSession(); } catch { /* already closed */ }
    }
    this.toStage({ type: 'state', state: 'idle' });
    if (this.active) this.setState('ready');
  },

  /* ---------- ending ---------- */
  /** Finish interview: one question, then the summary. The notes are optional; empty ones are said in the question. */
  async end() {
    if (!this.active || this.submitting) return;
    if (!this.expired) {
      const empty = !$('#student-diagnosis').value.trim() && !$('#student-symptoms').value.trim();
      const text = (empty ? 'Your notes are empty, so the feedback can’t judge a diagnosis. ' : '')
        + 'This ends the interview. You can’t return to this patient afterwards.';
      const choice = await ask('Are you sure you want to submit?', text, [
        { label: 'Cancel', value: '' },
        { label: 'Yes', value: 'submit', kind: 'primary' },
      ], { equal: true });
      if (choice !== 'submit' || !this.active) return;
    }
    this.finish();
  },

  timeUp() {
    if (!this.active) return;
    this.expired = true;
    if ($('#confirm-dialog').open) $('#confirm-dialog').close('');
    this.finish();
  },

  async finish() {
    if (this.submitting) return;
    this.submitting = true;
    $('#end-interview-button').disabled = true;
    this.endVoice();
    try {
      await Student.submit(this.expired);
    } catch (error) {
      if (this.active) toast(`Not submitted: ${error.message} Press Finish interview to try again.`, true);
      if (this.expired) this.setTalkEnabled(false);
    } finally {
      this.submitting = false;
      $('#end-interview-button').disabled = false;
    }
  },

  teardown() {
    if (!this.active && !this.conversation && !this.stage && !this.video) return;
    this.active = false;
    this.resetSpeech();
    clearInterval(this.watchdog);
    this.watchdog = null;
    if (this.conversation) {
      const session = this.conversation;
      this.conversation = null;
      session.endSession().catch(() => {});
    }
    if (this.stage) {
      const socket = this.stage;
      this.stage = null;
      try { socket.send(JSON.stringify({ type: 'state', state: 'idle' })); } catch { /* closed */ }
      socket.close();
    }
    if (this.video) {
      const socket = this.video;
      this.video = null;
      socket.close();
    }
    $('#screen-consult').classList.remove('notes-open');
  },
};

/* =========================================================================================
   debug panel (D, or ?debug=1): what the patient shows right now, and buttons to change it
   ========================================================================================= */
const DEBUG_EMOTIONS = ['neutral', 'happy', 'sad', 'fear', 'disgust', 'anger', 'surprise',
  'boredom', 'confidence', 'confusion', 'excitement', 'playfulness'];
const DEBUG_SIGNS = ['sweaty', 'pale', 'flushed', 'tears', 'red_eyes', 'tired', 'jaundice', 'cyanosis'];
const DEBUG_BREATHING = ['normal', 'fast_shallow', 'laboured', 'slow_deep', 'sobbing'];

const Debug = {
  open: false,
  face: null,
  faceAt: 0,
  built: false,
  intensity: 1,
  emotion: null,
  timer: null,
  controls: null,      // the inputs, to show what the patient really does after a reset or scene
  syncAfter: 0,        // a report newer than this updates the controls once
  signsSyncAfter: 0,   // signs fade for a few seconds, so they are read later

  toggle(on = !this.open) {
    this.open = on;
    $('#debug-panel').hidden = !on;
    clearInterval(this.timer);
    if (on) {
      this.build();
      this.syncAfter = performance.now();
      this.signsSyncAfter = performance.now();
      this.render();
      this.timer = setInterval(() => this.render(), 500);
    }
  },

  send(step) {
    Consult.toStage({ type: 'debug', step });
    const log = $('#debug-log');
    log.prepend(el('li', { text: `${new Date().toLocaleTimeString()}  ${step}` }));
    while (log.children.length > 30) log.lastChild.remove();
  },

  onFace(message) {
    this.face = message;
    this.faceAt = performance.now();
  },

  build() {
    if (this.built) return;
    this.built = true;
    const c = this.controls = { emotions: null, sliders: {}, signs: {}, breathing: null, cry: null, hold: null };

    // single choice: one chip of the row is on
    const choice = (items, onPick) => {
      const row = el('div', { class: 'debug-chips', role: 'radiogroup' });
      row.replaceChildren(...items.map(([value, label]) => el('button', {
        type: 'button', role: 'radio', 'aria-checked': 'false', 'data-value': value, text: label,
        onclick: () => { Debug.select(row, value); onPick(value); },
      })));
      return row;
    };
    // on/off: click again to switch it off
    const toggle = (label, onChange) => {
      const button = el('button', { type: 'button', class: 'debug-toggle', 'aria-pressed': 'false', text: label });
      button.addEventListener('click', () => {
        const on = button.getAttribute('aria-pressed') !== 'true';
        button.setAttribute('aria-pressed', String(on));
        onChange(on);
      });
      return button;
    };
    // one-off: plays once, nothing to switch off
    const once = (label, onClick) => el('button', { type: 'button', class: 'debug-once', text: label, onclick: onClick });
    const slider = (key, label, min, max, step, value, onChange) => {
      const out = el('output', { text: String(value) });
      const input = el('input', { type: 'range', min, max, step, value, 'aria-label': label });
      input.addEventListener('input', () => { out.textContent = input.value; });
      input.addEventListener('change', () => onChange(Number(input.value)));
      c.sliders[key] = { input, out };
      return el('div', { class: 'debug-row' }, el('span', { text: label }), input, out);
    };
    const section = (title, extra, ...children) => el('details', { class: 'debug-section', open: '' },
      el('summary', {}, el('span', { text: title }), extra || ''), ...children);
    const small = (label, onClick) => el('button', {
      type: 'button', class: 'debug-small', text: label,
      onclick: (event) => { event.preventDefault(); onClick(); },
    });

    // --- always visible: reset everything, hold, view
    c.hold = toggle('Hold AI', (on) => this.send('hold=' + (on ? 1 : 0)));
    c.hold.title = 'Ignore the AI director\'s emotion, pain and discomfort while you test';
    $('#debug-actions').replaceChildren(
      el('button', { type: 'button', class: 'debug-reset', text: 'Reset everything', title: 'Back to the case: mood, pain, breathing, signs, no crying, view recentred', onclick: () => this.resetAll() }),
      c.hold,
      el('button', { type: 'button', class: 'debug-small', text: 'Recentre view', onclick: () => Consult.resetLook() }),
      el('button', { type: 'button', class: 'debug-small', text: 'Hide UI (H)', onclick: () => Consult.setUiHidden(true) }),
    );

    // --- emotion
    c.emotions = choice(DEBUG_EMOTIONS.map((name) => [name, name]), (name) => {
      this.emotion = name;
      this.send(`${name}@${this.intensity}`);
    });

    // --- body
    c.breathing = choice(DEBUG_BREATHING.map((name) => [name, name.replace('_', ' ')]), (name) => this.send('breathing=' + name));
    c.cry = toggle('Crying', (on) => this.send('cry=' + (on ? 1 : 0)));

    $('#debug-controls').replaceChildren(
      section('Emotion', small('neutral', () => { this.select(c.emotions, 'neutral'); this.emotion = 'neutral'; this.send(`neutral@${this.intensity}`); }),
        c.emotions,
        slider('intensity', 'Strength', 0, 2, 0.1, this.intensity, (value) => {
          this.intensity = value;
          if (this.emotion) this.send(`${this.emotion}@${value}`);
        })),

      section('Body', null,
        slider('pain', 'Pain', 0, 10, 1, 0, (value) => this.send('pain=' + value)),
        slider('discomfort', 'Discomfort', 0, 1, 0.1, 0, (value) => this.send('discomfort=' + value)),
        el('h4', { text: 'Breathing' }), c.breathing,
        el('h4', { text: 'On / off' }), el('div', { class: 'debug-chips' }, c.cry),
        el('h4', { text: 'Once' }), el('div', { class: 'debug-chips' },
          once('Wince', () => this.send('wince')), once('Look away', () => this.send('lookaway')))),

      section('Visible signs', small('clear all', () => { this.send('signs='); this.setSigns({}); }),
        ...DEBUG_SIGNS.map((name) => slider('sign:' + name, name.replace('_', ' '), 0, 1, 0.1, 0, (value) => this.send(`sign=${name}@${value}`)))),

      section('Scenes', null, el('p', { class: 'debug-hint', text: 'Several changes at once, for showing a moment without waiting for the conversation.' }),
        el('div', { class: 'debug-chips' },
          once('Pain attack', () => this.scene('scene-attack')),
          once('Breaks down in tears', () => this.scene('scene-tears')),
          once('Calms down', () => this.scene('scene-calm')))),
    );
    for (const name of DEBUG_SIGNS) c.signs[name] = c.sliders['sign:' + name];
  },

  select(row, value) {
    $$('button', row).forEach((node) => node.setAttribute('aria-checked', String(node.dataset.value === value)));
  },

  setSlider(key, value) {
    const slider = this.controls?.sliders[key];
    if (!slider || document.activeElement === slider.input) return;
    slider.input.value = value;
    slider.out.textContent = slider.input.value;
  },

  setSigns(values) {
    for (const name of DEBUG_SIGNS) this.setSlider('sign:' + name, Math.round((values[name] || 0) * 10) / 10);
  },

  /** Everything back to the case, and the panel shows the case's values once Unreal reports them. */
  resetAll() {
    this.send('reset');
    Consult.resetLook();
    const c = this.controls;
    c.hold.setAttribute('aria-pressed', 'false');
    c.cry.setAttribute('aria-pressed', 'false');
    this.emotion = null;
    this.syncAfter = performance.now() + 300;
    this.signsSyncAfter = performance.now() + 6000;
  },

  /** The controls follow what Unreal reports (after opening the panel, a reset or a scene). */
  sync() {
    const face = this.face;
    if (!face || !this.controls) return;
    const c = this.controls;
    if (this.syncAfter && this.faceAt > this.syncAfter) {
      this.syncAfter = 0;
      if (face.emotion) this.select(c.emotions, face.emotion);
      if (typeof face.intensity === 'number') { this.intensity = face.intensity; this.setSlider('intensity', face.intensity); }
      if (typeof face.pain === 'number') this.setSlider('pain', Math.round(face.pain));
      if (typeof face.discomfort === 'number') this.setSlider('discomfort', Math.round(face.discomfort * 10) / 10);
      if (typeof face.breathing === 'string') this.select(c.breathing, face.breathing.split(',')[0].trim());
      if (typeof face.hold === 'boolean') c.hold.setAttribute('aria-pressed', String(face.hold));
    }
    if (this.signsSyncAfter && this.faceAt > this.signsSyncAfter) {
      this.signsSyncAfter = 0;
      this.setSigns(face.signs || {});
      if (typeof face.crying === 'number') c.cry.setAttribute('aria-pressed', String(face.crying > 0.5));
    }
  },

  /** A few steps at once, for recording a moment without waiting for the conversation to reach it. */
  scene(name) {
    const steps = {
      'scene-attack': ['fear@1.3', 'pain=8', 'breathing=fast_shallow', 'sign=sweaty@1', 'sign=pale@0.8', 'wince'],
      'scene-tears': ['sad@1.4', 'cry=1', 'sign=red_eyes@0.5'],
      'scene-calm': ['cry=0', 'neutral@0.6', 'pain=2', 'breathing=normal', 'sign=sweaty@0.3', 'sign=pale@0.3'],
    }[name] || [];
    steps.forEach((step) => this.send(step));
    if (name === 'scene-tears') this.controls.cry.setAttribute('aria-pressed', 'true');
    if (name === 'scene-calm') this.controls.cry.setAttribute('aria-pressed', 'false');
    this.syncAfter = performance.now() + 300;
    this.signsSyncAfter = performance.now() + 4000;
  },

  render() {
    if (!this.open) return;
    this.sync();
    const age = this.face ? (performance.now() - this.faceAt) / 1000 : null;
    $('#debug-age').textContent = age == null ? 'no report from Unreal yet'
      : age > 3 ? `last report ${Math.round(age)} s ago` : 'live';
    const format = (value) => {
      if (typeof value === 'number') return String(Math.round(value * 100) / 100);
      if (typeof value === 'boolean') return value ? 'yes' : 'no';
      if (Array.isArray(value)) return value.join(', ') || '–';
      if (value && typeof value === 'object') {
        const parts = Object.entries(value).map(([key, inner]) => `${key} ${format(inner)}`);
        return parts.join(', ') || '–';
      }
      return value == null || value === '' ? '–' : String(value);
    };
    const rows = [];
    for (const [key, value] of Object.entries(this.face || {})) {
      if (key !== 'type') rows.push([key, format(value)]);
    }
    const timing = Consult.timing;
    rows.push(['unreal clients', String(Consult.unreal)]);
    rows.push(['captions', `${timing.alignedTurns} word-timed, ${timing.plainTurns} whole-line`]);
    if (timing.textAfterAudioMs != null) rows.push(['reply text', `${timing.textAfterAudioMs} ms after its audio`]);
    $('#debug-state').replaceChildren(...rows.flatMap(([key, value]) => [el('dt', { text: key }), el('dd', { text: value })]));
  },
};

/* =========================================================================================
   start-up: wire the page
   ========================================================================================= */
function wire() {
  $$('[data-role]').forEach((button) => button.addEventListener('click', () => selectRole(button.dataset.role)));
  $$('.sidenav [data-view]').forEach((button) => button.addEventListener('click', () => {
    if (button.dataset.view === 'builder') Builder.open('new');
    Teacher.showView(button.dataset.view);
  }));
  document.addEventListener('click', (event) => {
    const action = event.target.closest('[data-action]')?.dataset.action;
    if (action === 'new-case') { Builder.open('new'); Teacher.showView('builder'); }
    if (action === 'back-to-library') { Builder.mode = null; Teacher.showView('library'); }
    if (action === 'to-patients') Student.toPatients();
  });

  // builder
  $('#case-form').addEventListener('submit', (event) => Builder.save(event));
  $('#next-button').addEventListener('click', () => Builder.next());
  $('#back-button').addEventListener('click', () => Builder.goto(Math.max(0, Builder.step - 1)));
  $$('.step-tab').forEach((tab) => tab.addEventListener('click', () => {
    const target = Number(tab.dataset.goto);
    if (target > Builder.step && !Builder.validStep(Builder.step)) return;
    Builder.goto(target);
  }));
  $('#duplicate-button').addEventListener('click', () => Builder.openCase(Builder.caseId, 'duplicate'));
  $('#gender').addEventListener('change', () => Builder.updateGender());
  $('#age').addEventListener('input', () => Builder.renderSummary());
  $('#personality-type').addEventListener('change', () => Builder.updatePersonality());
  $('#pain').addEventListener('input', () => { $('#pain-out').textContent = $('#pain').value + '/10'; });
  $('#case-form').addEventListener('input', () => Builder.renderSummary());
  $('#case-form').addEventListener('change', () => { $('#pain-out').textContent = $('#pain').value + '/10'; Builder.renderSummary(); });

  // responses
  $('#grading-form').addEventListener('submit', (event) => Responses.save(event));

  // student
  let nameTimer;
  $('#student-display-name').addEventListener('input', () => {
    storage('vip-student-name', Student.name());
    clearTimeout(nameTimer);
    nameTimer = setTimeout(() => Student.loadPatients(), 500);
  });
  $('#begin-interview-button').addEventListener('click', () => Student.begin());
  $$('[data-rv]').forEach((button) => button.addEventListener('click', () => Debrief.select(button.dataset.rv)));
  $('.rv-nav [role="tablist"]').addEventListener('keydown', (event) => {  // arrow keys move through the list
    const rows = $$('.rv-row');
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const at = rows.findIndex((b) => b.dataset.rv === Debrief.view);
    const next = rows[(at + step + rows.length) % rows.length];
    Debrief.select(next.dataset.rv);
    next.focus();
  });

  // consultation
  $('#mic-button').addEventListener('click', () => Consult.toggleVoice());
  $('#captions-toggle').addEventListener('click', (event) => {
    const on = event.currentTarget.getAttribute('aria-pressed') !== 'true';
    event.currentTarget.setAttribute('aria-pressed', String(on));
    event.currentTarget.title = on ? 'Captions on (click to hide)' : 'Captions off (click to show)';
    event.currentTarget.setAttribute('aria-label', on ? 'Hide captions' : 'Show captions');
    $('#screen-consult').classList.toggle('no-captions', !on);
  });
  $('#notes-toggle').addEventListener('click', () => Consult.setNotes(!$('#screen-consult').classList.contains('notes-open'), true));
  $('#notes-form').addEventListener('submit', (event) => {
    event.preventDefault();
  });
  $('#end-interview-button').addEventListener('click', () => Consult.end());
  $('#retry-button').addEventListener('click', () => Consult.load());
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && Consult.active && $('#screen-consult').classList.contains('notes-open') && !$('#confirm-dialog').open) Consult.setNotes(false);
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '') || $('#confirm-dialog').open;
    if (!Consult.active || typing || event.metaKey || event.ctrlKey || event.altKey) return;
    const key = event.key.toLowerCase();
    if (key === 'h') Consult.setUiHidden(!$('#screen-consult').classList.contains('ui-hidden'));
    else if (key === 'd') Debug.toggle();
    else if (key === 'c') $('#captions-toggle').click();
    else if (event.key.startsWith('Arrow')) {
      const step = 4;
      const { yaw, pitch } = Consult.look;
      if (event.key === 'ArrowLeft') Consult.setLook(yaw - step, pitch);
      if (event.key === 'ArrowRight') Consult.setLook(yaw + step, pitch);
      if (event.key === 'ArrowUp') Consult.setLook(yaw, pitch + step);
      if (event.key === 'ArrowDown') Consult.setLook(yaw, pitch - step);
      event.preventDefault();
    } else if (key === '0') Consult.resetLook();
  });
  $('#hide-ui-button').addEventListener('click', () => Consult.setUiHidden(!$('#screen-consult').classList.contains('ui-hidden')));
  $('#debug-close').addEventListener('click', () => Debug.toggle(false));
  let pointerTimer;
  $('#screen-consult').addEventListener('pointermove', () => {
    $('#screen-consult').classList.add('pointer-active');
    clearTimeout(pointerTimer);
    pointerTimer = setTimeout(() => $('#screen-consult').classList.remove('pointer-active'), 2000);
  });
  Consult.wireLook();
  window.addEventListener('beforeunload', () => Consult.teardown());

  $('#pain-out').textContent = '0/10';
  if (DIRECT_CASE) Student.openDirect(DIRECT_CASE);
  else show('screen-landing');
}

wire();
