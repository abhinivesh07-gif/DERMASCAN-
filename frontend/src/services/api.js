/**
 * Local Offline API Client for DermaScan AI.
 *
 * Communicates strictly with the local FastAPI backend (`127.0.0.1:8000` or
 * same-origin proxy). Zero external API keys or third-party cloud requests.
 */

const API_BASE = import.meta.env.VITE_API_BASE || '';

async function fetchWithTimeout(url, options = {}, timeoutMs = 45000) {
  const controller = new AbortController();
  const timerId = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } catch (err) {
    if (err?.name === 'AbortError') {
      const timeoutErr = new Error('The request timed out. Please try again.');
      timeoutErr.isTimeout = true;
      throw timeoutErr;
    }
    throw err;
  } finally {
    clearTimeout(timerId);
  }
}

async function handleResponse(res) {
  const contentType = res.headers.get('content-type') || '';
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    if (contentType.includes('application/json')) {
      try {
        const data = await res.json();
        message = data.detail || data.message || message;
      } catch {
        // keep default message
      }
    }
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  if (contentType.includes('application/json')) {
    return res.json();
  }
  return res;
}

function getHeaders(extra = {}) {
  const headers = { ...extra };
  const token = localStorage.getItem('dermascan_token');
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  const storedUserId = localStorage.getItem('dermascan_user_id');
  if (storedUserId) {
    headers['X-User-Id'] = storedUserId;
  }
  return headers;
}

export function clearAuthStorage() {
  localStorage.removeItem('dermascan_token');
  localStorage.removeItem('dermascan_user_id');
  localStorage.removeItem('dermascan_username');
  localStorage.removeItem('dermascan_email');
}

export function saveAuthSession(session) {
  if (session?.access_token) {
    localStorage.setItem('dermascan_token', session.access_token);
  }
  if (session?.user) {
    localStorage.setItem('dermascan_user_id', String(session.user.id));
    localStorage.setItem('dermascan_username', session.user.username);
    localStorage.setItem('dermascan_email', session.user.email || '');
  }
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/api/health`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function fetchModelInfo() {
  const res = await fetch(`${API_BASE}/api/model-info`, {
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export async function fetchKnowledgeCentre(lang = 'en') {
  const res = await fetch(`${API_BASE}/api/knowledge?lang=${encodeURIComponent(lang || 'en')}`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function assessConditionInput(query, maxResults = 3, lang = 'en') {
  const res = await fetch(`${API_BASE}/api/conditions/assess`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ query, max_results: maxResults, lang: lang || 'en' }),
  });
  return handleResponse(res);
}

export async function fetchDiseaseCatalog({
  q = '',
  group = 'all',
  tier = 'all',
  urgency = 'all',
  limit = 30,
  offset = 0,
  lang = 'en',
} = {}) {
  const params = new URLSearchParams();
  if (q && q.trim()) params.set('q', q.trim());
  params.set('group', group || 'all');
  params.set('tier', tier || 'all');
  params.set('urgency', urgency || 'all');
  params.set('limit', String(limit));
  params.set('offset', String(offset));
  params.set('lang', lang || 'en');

  const res = await fetchWithTimeout(
    `${API_BASE}/api/diseases?${params.toString()}`,
    {
      headers: getHeaders(),
      cache: 'no-store',
    },
    20000
  );
  return handleResponse(res);
}

export async function fetchDiseaseDetail(code, lang = 'en', autoRefresh = true) {
  const params = new URLSearchParams({
    lang: lang || 'en',
    auto_refresh: autoRefresh ? 'true' : 'false',
  });
  const res = await fetchWithTimeout(
    `${API_BASE}/api/diseases/${encodeURIComponent(code)}?${params.toString()}`,
    {
      headers: getHeaders(),
      cache: 'no-store',
    },
    30000
  );
  return handleResponse(res);
}

export async function refreshDiseaseLive(code, lang = 'en') {
  const effectiveLang = lang || 'en';
  const res = await fetchWithTimeout(
    `${API_BASE}/api/diseases/${encodeURIComponent(code)}/refresh?lang=${encodeURIComponent(effectiveLang)}`,
    {
      method: 'POST',
      headers: getHeaders(),
    },
    35000
  );
  return handleResponse(res);
}

export async function fetchStatistics(lang = 'en') {
  const res = await fetch(`${API_BASE}/api/statistics?lang=${encodeURIComponent(lang || 'en')}`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function precheckSkinPhoto(file) {
  const formData = new FormData();
  formData.append('file', file);
  const res = await fetchWithTimeout(
    `${API_BASE}/api/analyze/precheck`,
    {
      method: 'POST',
      headers: getHeaders(),
      body: formData,
    },
    20000
  );
  return handleResponse(res);
}

export async function analyzeImage(
  file,
  mode = 'dermoscopic',
  researchConsent = false,
  lang = 'en',
  clinicalIntake = null
) {
  const params = new URLSearchParams({
    mode,
    research_consent: researchConsent ? 'true' : 'false',
    lang: lang || 'en',
  });
  const url = `${API_BASE}/api/analyze?${params.toString()}`;

  // Retry once automatically if cloud host returns transient 502/503/504 during cold wake-up
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const formData = new FormData();
    formData.append('file', file);
    if (clinicalIntake && typeof clinicalIntake === 'object' && Object.keys(clinicalIntake).length > 0) {
      formData.append('clinical_intake', JSON.stringify(clinicalIntake));
    }
    try {
      const res = await fetchWithTimeout(
        url,
        {
          method: 'POST',
          headers: getHeaders(),
          body: formData,
        },
        75000
      );
      if ((res.status === 502 || res.status === 503 || res.status === 504) && attempt === 0) {
        await new Promise((resolve) => setTimeout(resolve, 2500));
        continue;
      }
      return handleResponse(res);
    } catch (err) {
      if (attempt === 0 && !err?.isTimeout) {
        await new Promise((resolve) => setTimeout(resolve, 2500));
        continue;
      }
      throw err;
    }
  }
  throw new Error('Analysis request could not be completed. Please try again.');
}

export async function fetchHistory({ category = '', quality = '', limit = 100, offset = 0, lang = 'en' } = {}) {
  const params = new URLSearchParams();
  if (category) params.set('category', category);
  if (quality) params.set('quality', quality);
  params.set('lang', lang || 'en');
  params.set('limit', String(limit));
  params.set('offset', String(offset));

  const res = await fetch(`${API_BASE}/api/history?${params.toString()}`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function fetchAnalysisById(id, lang = 'en') {
  const res = await fetch(`${API_BASE}/api/history/${id}?lang=${encodeURIComponent(lang || 'en')}`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function setAnalysisUnsuitable(id, unsuitable, lang = 'en') {
  const res = await fetch(`${API_BASE}/api/history/${id}/unsuitable?lang=${encodeURIComponent(lang || 'en')}`, {
    method: 'PATCH',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ unsuitable }),
  });
  return handleResponse(res);
}

export async function deleteAnalysis(id) {
  const res = await fetch(`${API_BASE}/api/history/${id}`, {
    method: 'DELETE',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export function getReportDownloadUrl(id, lang) {
  let effectiveLang = lang;
  if (!effectiveLang) {
    try {
      effectiveLang = localStorage.getItem('dermascan_language') || 'en';
    } catch {
      effectiveLang = 'en';
    }
  }
  return `${API_BASE}/api/history/${id}/report?lang=${encodeURIComponent(effectiveLang)}`;
}

export async function downloadAnalysisReport(id, lang) {
  const url = getReportDownloadUrl(id, lang);
  const res = await fetch(url, {
    method: 'GET',
    headers: getHeaders(),
    cache: 'no-store',
  });
  if (!res.ok) {
    return handleResponse(res);
  }
  const blob = await res.blob();
  const disposition = res.headers.get('content-disposition') || '';
  const match = disposition.match(/filename\*?=(?:UTF-8''|")?([^";\n]+)"?/i);
  let langTag = lang || 'en';
  if (!lang) {
    try {
      langTag = localStorage.getItem('dermascan_language') || 'en';
    } catch {
      langTag = 'en';
    }
  }
  langTag = String(langTag).split('-')[0] || 'en';
  const filename = match?.[1]
    ? decodeURIComponent(match[1])
    : `DermaScan_Report_DS-${String(id).padStart(5, '0')}_${langTag}.pdf`;
  const objectUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = objectUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

export function getMediaUrl(path) {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://')) return path;
  return `${API_BASE}${path}`;
}

export async function fetchCurrentUser() {
  const res = await fetch(`${API_BASE}/api/users/current`, {
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export async function registerUser({ username, email, password }) {
  const res = await fetch(`${API_BASE}/api/users/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, email, password }),
  });
  return handleResponse(res);
}

export async function loginUser({ username, password }) {
  const res = await fetch(`${API_BASE}/api/users/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  return handleResponse(res);
}

export async function deleteUserRecords(userId) {
  const res = await fetch(`${API_BASE}/api/users/${userId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

// --- Enhanced Auth Endpoints (Register, Login, Logout, Forgot/Reset Password) ---

export async function authRegister({ username, email, password, phone_number = '' }) {
  const payload = { username, email, password };
  if (phone_number && phone_number.trim()) {
    payload.phone_number = phone_number.trim();
  }
  const res = await fetch(`${API_BASE}/api/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await handleResponse(res);
  saveAuthSession(data);
  return data;
}

export async function authLogin({ username, password }) {
  // Always clear any previous session before attempting a new password login
  clearAuthStorage();
  const res = await fetch(`${API_BASE}/api/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  const data = await handleResponse(res);
  if (data?.access_token && data?.user?.username && data.user.username !== 'local_user') {
    saveAuthSession(data);
  }
  return data;
}

export async function authLogout() {
  try {
    await fetch(`${API_BASE}/api/auth/logout`, {
      method: 'POST',
      headers: getHeaders(),
    });
  } finally {
    clearAuthStorage();
  }
}

export async function authMe() {
  const res = await fetch(`${API_BASE}/api/auth/me`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function authForgotPassword(email) {
  const res = await fetch(`${API_BASE}/api/auth/forgot-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email }),
  });
  return handleResponse(res);
}

export async function authResetPassword({ reset_token = '', email = '', code = '', new_password }) {
  const body = { new_password };
  if (reset_token) body.reset_token = reset_token;
  if (email) body.email = email;
  if (code) body.code = code;
  const res = await fetch(`${API_BASE}/api/auth/reset-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return handleResponse(res);
}

// --- Email & Mobile Number OTP Verification / Passwordless Auth ---

export async function fetchFirebaseConfig() {
  const res = await fetch(`${API_BASE}/api/auth/firebase-config`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function authGoogleSignIn(idToken) {
  const res = await fetch(`${API_BASE}/api/auth/google`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ id_token: idToken }),
  });
  const data = await handleResponse(res);
  saveAuthSession(data);
  return data;
}

export async function authLinkGoogle(idToken) {
  const res = await fetch(`${API_BASE}/api/auth/google/link`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ id_token: idToken }),
  });
  return handleResponse(res);
}

export async function authUnlinkGoogle() {
  const res = await fetch(`${API_BASE}/api/auth/google/unlink`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export async function fetchOtpConfig() {
  const res = await fetch(`${API_BASE}/api/auth/otp/config`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function sendAuthOtp({ destination, purpose = 'login' }) {
  const res = await fetch(`${API_BASE}/api/auth/otp/send`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ channel: 'email', destination, purpose }),
  });
  return handleResponse(res);
}

export async function verifyAuthOtp({
  destination,
  code,
  purpose = 'login',
  username = '',
  password = '',
  challenge_id = null,
}) {
  const body = { channel: 'email', destination, code, purpose };
  if (username && username.trim()) body.username = username.trim();
  if (password && password.trim()) body.password = password.trim();
  if (challenge_id) body.challenge_id = Number(challenge_id);

  const res = await fetch(`${API_BASE}/api/auth/otp/verify`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  });
  const data = await handleResponse(res);
  saveAuthSession(data);
  return data;
}

// --- Account Settings & Privacy Controls (Profile, Change Password, Export, Delete Account) ---

export async function authUpdateProfile({ username, email }) {
  const body = {};
  if (username !== undefined) body.username = username;
  if (email !== undefined) body.email = email;
  const res = await fetch(`${API_BASE}/api/auth/profile`, {
    method: 'PATCH',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  });
  const data = await handleResponse(res);
  if (data?.access_token && data?.user) {
    saveAuthSession(data);
  }
  return data;
}

export async function authChangePassword({
  current_password = '',
  new_password,
  otp_first_password = false,
}) {
  const res = await fetch(`${API_BASE}/api/auth/change-password`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({
      current_password,
      new_password,
      otp_first_password,
    }),
  });
  return handleResponse(res);
}

export async function authExportMyData() {
  const res = await fetch(`${API_BASE}/api/auth/export`, {
    method: 'GET',
    headers: getHeaders(),
    cache: 'no-store',
  });
  const data = await handleResponse(res);
  const disposition = res.headers.get('content-disposition') || '';
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const filename =
    match?.[1] ||
    `dermascan-my-data-${new Date().toISOString().slice(0, 10)}.json`;
  return { data, filename };
}

export async function authDeleteMyAccount(confirmText) {
  const res = await fetch(`${API_BASE}/api/auth/account`, {
    method: 'DELETE',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ confirm_text: confirmText }),
  });
  const data = await handleResponse(res);
  clearAuthStorage();
  return data;
}

// --- AI Skincare Assistant Endpoints ---

export async function fetchAssistantPrompts(lang = 'en') {
  const res = await fetch(`${API_BASE}/api/assistant/prompts?lang=${encodeURIComponent(lang || 'en')}`, {
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export async function chatWithAssistant({
  message,
  analysis_id = null,
  conversation_id = null,
  language = 'en',
  history = [],
  web_search = true,
}) {
  const res = await fetchWithTimeout(
    `${API_BASE}/api/assistant/chat`,
    {
      method: 'POST',
      headers: getHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({
        message,
        analysis_id,
        conversation_id,
        language: language || 'en',
        history,
        web_search: Boolean(web_search),
      }),
    },
    52000
  );
  return handleResponse(res);
}

export async function chatWithAssistantFile({
  file,
  message = '',
  analysis_id = null,
  conversation_id = null,
  language = 'en',
  history = [],
  web_search = true,
}) {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('message', message || '');
  if (analysis_id !== null && analysis_id !== undefined && analysis_id !== '') {
    formData.append('analysis_id', String(analysis_id));
  }
  if (conversation_id !== null && conversation_id !== undefined && conversation_id !== '') {
    formData.append('conversation_id', String(conversation_id));
  }
  formData.append('language', language || 'en');
  formData.append('history', JSON.stringify(Array.isArray(history) ? history : []));
  formData.append('web_search', web_search ? 'true' : 'false');

  const res = await fetchWithTimeout(
    `${API_BASE}/api/assistant/chat-with-file`,
    {
      method: 'POST',
      headers: getHeaders(),
      body: formData,
    },
    60000
  );
  return handleResponse(res);
}

export async function transcribeAssistantAudio(audioBlob, language = 'en', filename = 'voice.webm') {
  const formData = new FormData();
  formData.append('file', audioBlob, filename);
  formData.append('language', language || 'en');

  const res = await fetchWithTimeout(
    `${API_BASE}/api/assistant/transcribe`,
    {
      method: 'POST',
      headers: getHeaders(),
      body: formData,
    },
    30000
  );
  return handleResponse(res);
}

export async function fetchAssistantConversations(limit = 50) {
  const res = await fetch(`${API_BASE}/api/assistant/conversations?limit=${limit}`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function fetchAssistantConversation(conversationId) {
  const res = await fetch(`${API_BASE}/api/assistant/conversations/${conversationId}`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function createAssistantConversation({ title = null, analysis_id = null, language = 'en' } = {}) {
  const res = await fetch(`${API_BASE}/api/assistant/conversations`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ title, analysis_id, language: language || 'en' }),
  });
  return handleResponse(res);
}

export async function renameAssistantConversation(conversationId, title) {
  const res = await fetch(`${API_BASE}/api/assistant/conversations/${conversationId}`, {
    method: 'PATCH',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ title }),
  });
  return handleResponse(res);
}

export async function deleteAssistantConversation(conversationId) {
  const res = await fetch(`${API_BASE}/api/assistant/conversations/${conversationId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export async function fetchBotMemories() {
  const res = await fetch(`${API_BASE}/api/assistant/memories`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function addBotMemory({ topic, instruction }) {
  const res = await fetch(`${API_BASE}/api/assistant/memories`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ topic, instruction }),
  });
  return handleResponse(res);
}

export async function deleteBotMemory(memoryId) {
  const res = await fetch(`${API_BASE}/api/assistant/memories/${memoryId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

// --- Continuous Model Improvement (MLOps) Endpoints ---

export async function fetchMlopsOverview() {
  const res = await fetch(`${API_BASE}/api/mlops/overview`, { headers: getHeaders(), cache: 'no-store' });
  return handleResponse(res);
}

export async function fetchContributions({ status = '', mode = '' } = {}) {
  const params = new URLSearchParams();
  if (status) params.set('status', status);
  if (mode) params.set('mode', mode);
  const res = await fetch(`${API_BASE}/api/mlops/contributions?${params.toString()}`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function contributeAnalysisForResearch(analysisId) {
  const res = await fetch(`${API_BASE}/api/mlops/contributions/from-analysis/${analysisId}`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export async function revokeContributionConsent(contributionId) {
  const res = await fetch(`${API_BASE}/api/mlops/contributions/${contributionId}/revoke-consent`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export async function annotateContribution(contributionId, payload) {
  const res = await fetch(`${API_BASE}/api/mlops/contributions/${contributionId}/annotate`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return handleResponse(res);
}

export async function verifyContribution(contributionId, payload) {
  const res = await fetch(`${API_BASE}/api/mlops/contributions/${contributionId}/verify`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return handleResponse(res);
}

export async function fetchDatasetVersions(mode = '') {
  const q = mode ? `?mode=${encodeURIComponent(mode)}` : '';
  const res = await fetch(`${API_BASE}/api/mlops/datasets${q}`, { headers: getHeaders(), cache: 'no-store' });
  return handleResponse(res);
}

export async function createDatasetVersion(payload) {
  const res = await fetch(`${API_BASE}/api/mlops/datasets/create`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return handleResponse(res);
}

export async function fetchModelVersions(mode = '') {
  const q = mode ? `?mode=${encodeURIComponent(mode)}` : '';
  const res = await fetch(`${API_BASE}/api/mlops/models${q}`, { headers: getHeaders(), cache: 'no-store' });
  return handleResponse(res);
}

export async function triggerControlledRetrain(payload) {
  const res = await fetch(`${API_BASE}/api/mlops/retrain`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return handleResponse(res);
}

export async function promoteModelVersion(versionId) {
  const res = await fetch(`${API_BASE}/api/mlops/models/${versionId}/promote`, {
    method: 'POST',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

export async function rollbackModelVersion(payload) {
  const res = await fetch(`${API_BASE}/api/mlops/models/rollback`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return handleResponse(res);
}

// --- Hybrid Online + Offline Status, Updates & Explicit-Consent Backup Sync ---

export async function fetchHybridStatus() {
  const res = await fetch(`${API_BASE}/api/hybrid/status`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function fetchHybridUpdates(online = true) {
  const res = await fetch(`${API_BASE}/api/hybrid/updates?online=${online ? 'true' : 'false'}`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function fetchSyncQueue() {
  const res = await fetch(`${API_BASE}/api/hybrid/sync/queue`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function queueRecordForSync(analysisId, explicitConsent = true, includeImage = false) {
  const res = await fetch(`${API_BASE}/api/hybrid/sync/queue`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({
      analysis_id: analysisId,
      explicit_consent: explicitConsent,
      include_image: includeImage,
    }),
  });
  return handleResponse(res);
}

export async function runPendingSync(isOnline = true) {
  const res = await fetch(`${API_BASE}/api/hybrid/sync/run`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ is_online: isOnline }),
  });
  return handleResponse(res);
}

export async function cancelSyncRecord(syncId) {
  const res = await fetch(`${API_BASE}/api/hybrid/sync/queue/${syncId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  });
  return handleResponse(res);
}

// --- Zero-Retention Body Map & Lesion Evolution Endpoints ---

export async function fetchBodySpots() {
  const res = await fetch(`${API_BASE}/api/spots`, {
    headers: getHeaders(),
    cache: 'no-store',
  });
  return handleResponse(res);
}

export async function createBodySpot(payload) {
  const res = await fetch(`${API_BASE}/api/spots`, {
    method: 'POST',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return handleResponse(res);
}

export async function updateBodySpot(spotId, payload) {
  const res = await fetch(`${API_BASE}/api/spots/${spotId}`, {
    method: 'PATCH',
    headers: getHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  });
  return handleResponse(res);
}

export async function deleteBodySpot(spotId) {
  const res = await fetch(`${API_BASE}/api/spots/${spotId}`, {
    method: 'DELETE',
    headers: getHeaders(),
  });
  return handleResponse(res);
}
