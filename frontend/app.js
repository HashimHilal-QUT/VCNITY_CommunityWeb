const api = '/api';

const el = (id) => document.getElementById(id);
const page = document.body.dataset.page || 'home';

let sessionId = localStorage.getItem('vcnity_session_id') || '';
let currentUser = JSON.parse(localStorage.getItem('vcnity_user') || 'null');
let adminState = { events: [], knowledge: [], members: [] };
const memberPaging = {
  memberList: { page: 1, pageSize: 24, items: [] },
  adminMemberList: { page: 1, pageSize: 12, items: [] },
};

function isLoggedIn() {
  return Boolean(sessionId && currentUser);
}

function role() {
  const value = (currentUser?.role || '').toLowerCase();
  return value === 'reader' ? 'member' : value;
}

function canContribute() {
  return ['admin', 'contributor'].includes(role());
}

const roleLabels = { admin: 'Administrator', contributor: 'Contributor', member: 'Member' };

function isAdmin() {
  return role() === 'admin';
}

function navAllowed(requirement) {
  if (!requirement) return true;
  if (requirement === 'guest') return !isLoggedIn();
  if (requirement === 'user') return isLoggedIn();
  if (requirement === 'contributor') return canContribute();
  if (requirement === 'admin') return isAdmin();
  return true;
}

function sessionHeaders() {
  return sessionId ? { 'X-Session-Id': sessionId } : {};
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}), ...sessionHeaders() };
  if (!(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const res = await fetch(`${api}${path}`, { ...options, headers });
  let data;
  try {
    data = await res.json();
  } catch (_) {
    data = { success: false, message: `Invalid API response. HTTP ${res.status}` };
  }
  return { httpStatus: res.status, ...data };
}

function escapeHtml(value = '') {
  return String(value).replace(/[&<>'"]/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
  }[char]));
}

function setHtml(id, html) {
  const node = el(id);
  if (node) node.innerHTML = html;
}

function show(id, visible) {
  const node = el(id);
  if (node) node.classList.toggle('hidden', !visible);
}

function setText(id, text) {
  const node = el(id);
  if (node) node.textContent = text;
}

function contentId(item) {
  return item.id || item.event_id || item.post_id || item.member_id || '';
}

function renderAuthState() {
  document.querySelectorAll('[data-auth="guest"]').forEach((node) => node.classList.toggle('hidden', isLoggedIn()));
  document.querySelectorAll('[data-auth="user"]').forEach((node) => node.classList.toggle('hidden', !isLoggedIn()));
  document.querySelectorAll('[data-auth="contributor"]').forEach((node) => node.classList.toggle('hidden', !canContribute()));
  document.querySelectorAll('[data-auth="admin"]').forEach((node) => node.classList.toggle('hidden', !isAdmin()));
  document.querySelectorAll('[data-admin-only-controls]').forEach((node) => {
    const disabled = !isAdmin();
    node.classList.toggle('is-disabled', disabled);
    node.querySelectorAll('input, select, textarea, button').forEach((control) => {
      control.disabled = disabled;
      control.setAttribute('aria-disabled', disabled ? 'true' : 'false');
    });
  });
  document.querySelectorAll('[data-requires]').forEach((node) => {
    const allowed = navAllowed(node.dataset.requires);
    node.classList.toggle('nav-disabled', !allowed);
    node.setAttribute('aria-disabled', allowed ? 'false' : 'true');
    node.tabIndex = allowed ? 0 : -1;
  });
  document.querySelectorAll('[data-user-summary]').forEach((node) => {
    node.textContent = isLoggedIn() ? `${currentUser.full_name || currentUser.email} (${roleLabels[role()] || role()})` : '';
  });
}

function renderEvents(items, admin = false) {
  const rows = Array.isArray(items) ? items : [];
  if (!rows.length) return '<p class="notice">No events have been published yet.</p>';
  return rows.map((x) => `
    <article class="item">
      ${x.cover_image_url ? `<img src="${escapeHtml(x.cover_image_url)}" alt="${escapeHtml(x.title)}">` : ''}
      <div class="item-body">
        <span class="badge">${escapeHtml(x.event_date || 'Event')}</span>
        <h3>${escapeHtml(x.title || 'Untitled event')}</h3>
        <p>${escapeHtml(x.summary || x.body || '')}</p>
        ${x.venue || x.city ? `<p class="meta">${escapeHtml([x.venue, x.city].filter(Boolean).join(', '))}</p>` : ''}
      </div>
      ${admin ? renderAdminActions('events', contentId(x)) : ''}
    </article>
  `).join('');
}

function renderKnowledge(items, admin = false) {
  const rows = Array.isArray(items) ? items : [];
  if (!rows.length) return '<p class="notice">No Knowledge Hub resources have been published yet.</p>';
  return rows.map((x) => `
    <article class="item">
      ${x.cover_image_url ? `<img src="${escapeHtml(x.cover_image_url)}" alt="${escapeHtml(x.title)}">` : ''}
      <div class="item-body">
        <span class="badge">${escapeHtml(x.tags || 'Knowledge')}</span>
        <h3>${escapeHtml(x.title || 'Untitled article')}</h3>
        <p>${escapeHtml(x.summary || x.body || '')}</p>
      </div>
      ${admin ? renderAdminActions('knowledge', contentId(x)) : ''}
    </article>
  `).join('');
}

function renderMembers(items, admin = false) {
  const rows = Array.isArray(items) ? items : [];
  if (!rows.length) return '<p class="notice">No members matched the current filters.</p>';
  const disableActions = page === 'admin' && !isAdmin();
  return rows.map((a) => `
    <article class="item member-item">
      ${a.profile_image_url ? `<img src="${escapeHtml(a.profile_image_url)}" alt="${escapeHtml(a.full_name)}">` : ''}
      <div class="item-body">
        <span class="badge">${escapeHtml(a.graduation_year || 'Member')}</span>
        <h3>${escapeHtml(a.full_name || 'Unnamed member')}</h3>
        <p>${escapeHtml([a.degree, a.department].filter(Boolean).join(' - '))}</p>
        <p>${escapeHtml([a.current_position, a.current_company].filter(Boolean).join(' at '))}</p>
        <p class="meta">${escapeHtml([a.city, a.country].filter(Boolean).join(', '))}</p>
        ${a.skills ? `<p>${escapeHtml(a.skills)}</p>` : ''}
        ${a.linkedin_url ? `<p><a href="${escapeHtml(a.linkedin_url)}" target="_blank" rel="noopener">LinkedIn</a></p>` : ''}
      </div>
      ${admin ? renderAdminActions('members', a.member_id, disableActions) : ''}
    </article>
  `).join('');
}

function memberPageSize(target) {
  return target === 'adminMemberList' ? 12 : 24;
}

function memberTargetLabel(target) {
  return target === 'adminMemberList' ? 'admin member records' : 'member profiles';
}

function setMemberPage(target, pageNumber) {
  const state = memberPaging[target];
  if (!state) return;
  const pageCount = Math.max(1, Math.ceil(state.items.length / state.pageSize));
  state.page = Math.min(Math.max(1, pageNumber), pageCount);
  renderMembersPage(target);
}

function renderMembersPager(target, page, pageCount, total, from, to) {
  const label = memberTargetLabel(target);
  if (!total) return '';
  return `
    <div class="pagination" aria-label="${escapeHtml(label)} pagination">
      <p class="pagination-summary">Showing ${from}-${to} of ${total} ${escapeHtml(label)}</p>
      <div class="pagination-actions">
        <button type="button" class="secondary" data-member-page-target="${escapeHtml(target)}" data-member-page="first" ${page <= 1 ? 'disabled' : ''}>First</button>
        <button type="button" class="secondary" data-member-page-target="${escapeHtml(target)}" data-member-page="prev" ${page <= 1 ? 'disabled' : ''}>Previous</button>
        <span class="page-indicator">Page ${page} of ${pageCount}</span>
        <button type="button" class="secondary" data-member-page-target="${escapeHtml(target)}" data-member-page="next" ${page >= pageCount ? 'disabled' : ''}>Next</button>
        <button type="button" class="secondary" data-member-page-target="${escapeHtml(target)}" data-member-page="last" ${page >= pageCount ? 'disabled' : ''}>Last</button>
      </div>
    </div>
  `;
}

function renderMembersPage(target) {
  const state = memberPaging[target];
  if (!state) return;
  const total = state.items.length;
  const pageCount = Math.max(1, Math.ceil(total / state.pageSize));
  state.page = Math.min(Math.max(1, state.page), pageCount);

  if (!total) {
    setHtml(target, renderMembers([], page === 'admin'));
    return;
  }

  const start = (state.page - 1) * state.pageSize;
  const pageItems = state.items.slice(start, start + state.pageSize);
  const from = start + 1;
  const to = start + pageItems.length;
  setHtml(target, `${renderMembersPager(target, state.page, pageCount, total, from, to)}${renderMembers(pageItems, page === 'admin')}${renderMembersPager(target, state.page, pageCount, total, from, to)}`);
}

function renderAdminActions(type, id, disabled = false) {
  const disabledAttributes = disabled ? 'disabled aria-disabled="true"' : '';
  return `
    <div class="actions">
      <button type="button" class="secondary" data-edit="${escapeHtml(type)}" data-id="${escapeHtml(id)}" ${disabledAttributes}>Edit</button>
      <button type="button" class="danger" data-delete="${escapeHtml(type)}" data-id="${escapeHtml(id)}" ${disabledAttributes}>Delete</button>
    </div>
  `;
}

async function loadEvents(target = 'eventList') {
  const data = await request('/events');
  setHtml(target, data.success ? renderEvents(data.data, page === 'admin') : `<p class="error">${escapeHtml(data.message || 'Unable to load events.')}</p>`);
  if (data.success && page === 'admin') adminState.events = data.data;
}

async function loadKnowledge(target = 'knowledgeList') {
  if (!isLoggedIn()) {
    setHtml(target, '<p class="notice">Please login to read the Knowledge Base.</p>');
    return;
  }
  const data = await request('/knowledge');
  setHtml(target, data.success ? renderKnowledge(data.data, page === 'admin') : `<p class="error">${escapeHtml(data.message || 'Unable to load knowledge articles.')}</p>`);
  if (data.success && page === 'admin') adminState.knowledge = data.data;
}

function memberParams() {
  return new URLSearchParams({
    name: el('qName')?.value || '',
    graduation_year: el('qGraduationYear')?.value || '',
    degree: el('qDegree')?.value || '',
    department: el('qDepartment')?.value || '',
    company: el('qCompany')?.value || '',
    country: el('qCountry')?.value || '',
    city: el('qCity')?.value || '',
    skills: el('qSkills')?.value || '',
  });
}

async function loadMembers(target = 'memberList') {
  if (!isLoggedIn()) {
    setHtml(target, '<p class="notice">Please sign in to search the member directory.</p>');
    return;
  }
  const params = memberParams();
  if (target === 'adminMemberList' && isAdmin()) params.set('admin', '1');
  const data = await request(`/members?${params.toString()}`);
  if (!data.success) {
    setHtml(target, `<p class="error">${escapeHtml(data.message || 'Unable to load members.')}</p>`);
    return;
  }

  if (!memberPaging[target]) memberPaging[target] = { page: 1, pageSize: memberPageSize(target), items: [] };
  memberPaging[target].items = Array.isArray(data.data) ? data.data : [];
  memberPaging[target].pageSize = memberPageSize(target);
  memberPaging[target].page = 1;
  renderMembersPage(target);
  if (page === 'admin') adminState.members = memberPaging[target].items;
}

function goAfterLogin() {
  const next = new URLSearchParams(window.location.search).get('next');
  const target = next && next.startsWith('/') && !next.startsWith('//') && !next.includes('\\')
    && next.split(/[?#]/)[0] !== '/pages/login.html' ? next : '/';
  window.location.replace(target);
}

async function login() {
  const button = el('loginButton');
  if (button.disabled) return;
  button.disabled = true;
  button.textContent = 'Signing in...';
  setText('loginStatus', '');
  let redirecting = false;
  try {
    const data = await request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email: el('email').value, password: el('password').value })
    });
    if (!data.success) {
      setText('loginStatus', data.message || 'Unable to sign in.');
      return;
    }
    sessionId = data.data.session_id;
    currentUser = data.data.user;
    localStorage.setItem('vcnity_session_id', sessionId);
    localStorage.setItem('vcnity_user', JSON.stringify(currentUser));
    // Navigate directly. Rendering the signed-in state on this page just before
    // navigation caused a distracting confirmation-panel flash.
    goAfterLogin();
    redirecting = true;
  } catch (_) {
    setText('loginStatus', 'Unable to sign in. Please try again.');
  } finally {
    if (!redirecting) {
      button.disabled = false;
      button.textContent = 'Sign in';
    }
  }
}

async function register(event) {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form.reportValidity()) return;
  const password = el('registrationPassword').value;
  if (password !== el('registrationConfirm').value) {
    setText('registrationStatus', 'Passwords do not match.');
    return;
  }
  if (new TextEncoder().encode(password).length > 72) {
    setText('registrationStatus', 'Password must not exceed 72 UTF-8 bytes.');
    return;
  }
  const button = el('registerButton');
  button.disabled = true;
  setText('registrationStatus', 'Submitting registration...');
  try {
    const data = await request('/register', {
      method: 'POST',
      body: JSON.stringify({
        full_name: el('registrationName').value,
        email: el('registrationEmail').value,
        password
      })
    });
    setText('registrationStatus', data.message || 'Unable to submit registration.');
    if (data.success) {
      form.reset();
      form.classList.add('hidden');
      show('registrationSubmitted', true);
    }
  } catch (_) {
    setText('registrationStatus', 'Unable to submit registration. Please try again.');
  } finally {
    button.disabled = false;
  }
}

async function loadRegistrations() {
  if (!isAdmin()) return;
  try {
    const data = await request('/registrations');
    if (!data.success) {
      setText('registrationReviewStatus', data.message || 'Unable to load registrations.');
      return;
    }
    const items = Array.isArray(data.data) ? data.data : [];
    setText('pendingRegistrationCount', String(items.length));
    setHtml('registrationList', items.length ? items.map((item, index) => `
      <article class="item registration-request">
        <div class="item-body">
          <span class="badge">Pending approval</span>
          <h3>${escapeHtml(item.full_name)}</h3>
          <p>${escapeHtml(item.email)}</p>
          <label class="field-label" for="reviewRole${index}">Assign role</label>
          <select id="reviewRole${index}" data-review-role aria-label="Assign account role">
            <option value="">Select a role</option>
            <option value="member">Member</option>
            <option value="contributor">Contributor</option>
            <option value="admin">Administrator</option>
          </select>
          <div class="actions" data-review-email="${escapeHtml(item.email)}">
            <button type="button" data-review-decision="approve">Approve</button>
            <button type="button" data-review-decision="reject" class="danger">Reject</button>
          </div>
        </div>
      </article>`).join('') : '<p class="notice">No pending registrations.</p>');
  } catch (_) {
    setText('registrationReviewStatus', 'Unable to load registrations. Try again.');
  }
}

async function reviewRegistration(button) {
  if (!isAdmin() || button.disabled) return;
  const actions = button.closest('[data-review-email]');
  const card = actions.closest('.registration-request');
  const role = card.querySelector('[data-review-role]').value;
  const decision = button.dataset.reviewDecision;
  if (decision === 'approve' && !role) {
    setText('registrationReviewStatus', 'Select a role before approving.');
    card.querySelector('[data-review-role]').focus();
    return;
  }
  if (decision === 'reject' && !window.confirm('Reject this registration request?')) return;
  const buttons = actions.querySelectorAll('button');
  buttons.forEach(node => { node.disabled = true; });
  setText('registrationReviewStatus', 'Saving decision...');
  try {
    const data = await request('/registrations/review', {
      method: 'POST',
      body: JSON.stringify({ email: actions.dataset.reviewEmail, decision, role })
    });
    setText('registrationReviewStatus', data.message || 'Unable to review request.');
    if (data.success || data.httpStatus === 409) await loadRegistrations();
  } catch (_) {
    setText('registrationReviewStatus', 'Unable to save decision. Please try again.');
  } finally {
    buttons.forEach(node => { node.disabled = false; });
  }
}

async function logout() {
  if (sessionId) await request('/auth/logout', { method: 'POST' });
  sessionId = '';
  currentUser = null;
  localStorage.removeItem('vcnity_session_id');
  localStorage.removeItem('vcnity_user');
  renderAuthState();
  if (page !== 'home') window.location.href = '/';
}

async function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

async function uploadSelectedImage(file, target) {
  if (!file) return '';
  if (file.size > 3 * 1024 * 1024) throw new Error('Image exceeds the 3 MiB upload limit. Please choose a smaller image.');
  const uploaded = await request('/media/upload', {
    method: 'POST',
    body: JSON.stringify({ target, file_name: file.name, content_base64: await fileToBase64(file) })
  });
  if (!uploaded.success) throw new Error(uploaded.message || 'Image upload failed.');
  return uploaded.data.url;
}

function contentPayload() {
  return {
    title: el('contentTitle').value,
    summary: el('contentSummary').value,
    body: el('contentBody').value,
    event_date: el('contentEventDate').value,
    venue: el('contentVenue').value,
    city: el('contentCity').value,
    tags: el('contentTags').value,
    cover_image_url: el('contentImageUrl').value.trim(),
    status: el('contentStatus').value || 'published',
  };
}

async function saveContent() {
  try {
    setText('contentStatusText', 'Saving...');
    const type = el('contentType').value;
    const id = el('contentId').value;
    const payload = contentPayload();
    const upload = await uploadSelectedImage(el('contentImage').files[0], type === 'events' ? 'event' : 'knowledge');
    if (upload) payload.cover_image_url = upload;
    const data = await request(id ? `/${type}/${id}` : `/${type}`, {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(payload)
    });
    setText('contentStatusText', data.message || '');
    if (data.success) {
      resetContentForm();
      await refreshAdmin();
    }
  } catch (err) {
    setText('contentStatusText', err.message || 'Failed to save content.');
  }
}

function memberPayload() {
  return {
    full_name: el('aFullName').value,
    email: el('aEmail').value,
    mobile: el('aMobile').value,
    graduation_year: el('aGraduationYear').value,
    degree: el('aDegree').value,
    department: el('aDepartment').value,
    current_company: el('aCompany').value,
    current_position: el('aPosition').value,
    city: el('aCity').value,
    country: el('aCountry').value,
    skills: el('aSkills').value,
    linkedin_url: el('aLinkedin').value,
    profile_image_url: el('aProfileImageUrl').value.trim(),
    bio: el('aBio').value,
    status: el('aStatus').value || 'active',
    role: el('aRole').value || 'member',
    visibility: 'visible',
  };
}

async function saveMember() {
  const id = el('aId').value;
  const data = await request(id ? `/members/${id}` : '/members', {
    method: id ? 'PUT' : 'POST',
    body: JSON.stringify(memberPayload())
  });
  setText('memberAdminStatus', data.message || '');
  if (data.success) {
    resetMemberForm();
    await refreshAdmin();
  }
}

async function deleteAdminItem(type, id) {
  if (!id) return;
  const routeType = type === 'members' ? 'members' : type;
  const data = await request(`/${routeType}/${id}`, { method: 'DELETE' });
  setText('adminStatus', data.message || '');
  if (data.success) await refreshAdmin();
}

function editContent(type, id) {
  const item = adminState[type].find((x) => contentId(x) === id);
  if (!item) return;
  el('contentType').value = type;
  el('contentId').value = id;
  el('contentTitle').value = item.title || '';
  el('contentSummary').value = item.summary || '';
  el('contentBody').value = item.body || '';
  el('contentEventDate').value = item.event_date || '';
  el('contentVenue').value = item.venue || '';
  el('contentCity').value = item.city || '';
  el('contentTags').value = item.tags || '';
  el('contentImageUrl').value = item.cover_image_url || '';
  el('contentStatus').value = item.status || 'published';
  setText('contentStatusText', `Editing ${item.title || id}`);
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function editMember(id) {
  const item = adminState.members.find((x) => x.member_id === id);
  if (!item) return;
  el('aId').value = id;
  el('aFullName').value = item.full_name || '';
  el('aEmail').value = item.email || '';
  el('aMobile').value = item.mobile || '';
  el('aGraduationYear').value = item.graduation_year || '';
  el('aDegree').value = item.degree || '';
  el('aDepartment').value = item.department || '';
  el('aCompany').value = item.current_company || '';
  el('aPosition').value = item.current_position || '';
  el('aCity').value = item.city || '';
  el('aCountry').value = item.country || '';
  el('aSkills').value = item.skills || '';
  el('aLinkedin').value = item.linkedin_url || '';
  el('aProfileImageUrl').value = item.profile_image_url || '';
  el('aBio').value = item.bio || '';
  el('aStatus').value = item.status || 'active';
  el('aRole').value = item.role || 'member';
  setText('memberAdminStatus', `Editing ${item.full_name || id}`);
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function resetContentForm() {
  ['contentId', 'contentTitle', 'contentSummary', 'contentBody', 'contentEventDate', 'contentVenue', 'contentCity', 'contentTags', 'contentImageUrl'].forEach((id) => { if (el(id)) el(id).value = ''; });
  if (el('contentImage')) el('contentImage').value = '';
  if (el('contentStatus')) el('contentStatus').value = 'published';
}

function resetMemberForm() {
  ['aId', 'aFullName', 'aEmail', 'aMobile', 'aGraduationYear', 'aDegree', 'aDepartment', 'aCompany', 'aPosition', 'aCity', 'aCountry', 'aSkills', 'aLinkedin', 'aProfileImageUrl', 'aBio'].forEach((id) => { if (el(id)) el(id).value = ''; });
  if (el('aStatus')) el('aStatus').value = 'active';
  if (el('aRole')) el('aRole').value = 'member';
}

function updateAdminCounts() {
  setText('countMembers', adminState.members.length);
  setText('countEvents', adminState.events.length);
  setText('countKnowledge', adminState.knowledge.length);
}

async function refreshAdmin() {
  if (!canContribute()) {
    setHtml('adminWorkspace', '<p class="notice">Contributor or admin access is required for this page.</p>');
    return;
  }
  const tasks = [loadEvents('adminEventList'), loadKnowledge('adminKnowledgeList'), loadMembers('adminMemberList')];
  if (isAdmin()) tasks.push(loadRegistrations());
  await Promise.all(tasks);
  updateAdminCounts();
  renderAuthState();
}

function wireEvents() {
  el('loginButton')?.addEventListener('click', login);
  el('registrationForm')?.addEventListener('submit', register);
  el('refreshRegistrations')?.addEventListener('click', loadRegistrations);
  el('logoutButton')?.addEventListener('click', logout);
  el('searchButton')?.addEventListener('click', () => loadMembers());
  el('saveContentButton')?.addEventListener('click', saveContent);
  el('resetContentButton')?.addEventListener('click', resetContentForm);
  el('saveMemberButton')?.addEventListener('click', saveMember);
  el('resetMemberButton')?.addEventListener('click', resetMemberForm);
  document.addEventListener('click', (event) => {
    const disabledNav = event.target.closest('[data-requires].nav-disabled');
    if (disabledNav) {
      event.preventDefault();
      return;
    }
    const review = event.target.closest('[data-review-decision]');
    if (review) { reviewRegistration(review); return; }
    const edit = event.target.closest('[data-edit]');
    const del = event.target.closest('[data-delete]');
    const pageControl = event.target.closest('[data-member-page]');
    if (pageControl && !pageControl.disabled) {
      const target = pageControl.dataset.memberPageTarget;
      const state = memberPaging[target];
      if (!state) return;
      const pageCount = Math.max(1, Math.ceil(state.items.length / state.pageSize));
      const nextPage = {
        first: 1,
        prev: state.page - 1,
        next: state.page + 1,
        last: pageCount,
      }[pageControl.dataset.memberPage];
      if (nextPage) setMemberPage(target, nextPage);
      return;
    }
    if (edit?.disabled || del?.disabled) return;
    if (edit) {
      const type = edit.dataset.edit;
      if (type === 'members') editMember(edit.dataset.id);
      else editContent(type, edit.dataset.id);
    }
    if (del) deleteAdminItem(del.dataset.delete, del.dataset.id);
  });
}

function wireMobileNavigation() {
  document.querySelectorAll('.topnav').forEach((nav) => {
    const toggle = nav.querySelector('.nav-toggle');
    const menu = nav.querySelector('.nav-links');

    if (!toggle || !menu) return;

    const setOpen = (open) => {
      nav.classList.toggle('nav-open', open);
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      toggle.setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation');
    };

    toggle.addEventListener('click', () => {
      setOpen(!nav.classList.contains('nav-open'));
    });

    menu.addEventListener('click', (event) => {
      if (event.target.closest('a')) setOpen(false);
    });

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        setOpen(false);
        toggle.focus();
      }
    });

    window.addEventListener('resize', () => {
      if (window.innerWidth > 980) setOpen(false);
    });
  });
}

async function init() {
  // Refresh roles and approval state from the server before showing privileged controls.
  if (sessionId) {
    try {
      const data = await request('/auth/me');
      if (data.success) {
        currentUser = data.data;
        localStorage.setItem('vcnity_user', JSON.stringify(currentUser));
      } else if (data.httpStatus === 401) {
        sessionId = ''; currentUser = null;
        localStorage.removeItem('vcnity_session_id');
        localStorage.removeItem('vcnity_user');
      }
    } catch (_) { /* API authorization still applies during connectivity problems. */ }
  }
  if (page === "login" && isLoggedIn()) {
    goAfterLogin();
    return;
  }
  renderAuthState();
  wireEvents();
  wireMobileNavigation();
  if (page === 'home' || page === 'events') await loadEvents();
  if (page === 'knowledge') await loadKnowledge();
  if (page === 'members') await loadMembers();
  if (page === 'admin') await refreshAdmin();
}

init();

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/service-worker.js')
      .catch((error) => console.warn('VCNITY offline support unavailable:', error));
  });
}
