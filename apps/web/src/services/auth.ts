// apps/web/src/services/auth.ts
import { API_BASE_URL, apiFetch } from './api';

export interface UserAccount {
  id: string;
  name: string;
  email: string;
  phone: string;
  businessType: string;
  storeName?: string;
  tenantId?: string;
  createdAt: string;
  role?: string;
  token?: string;
}

const STORAGE_CURRENT_USER_KEY = 'techzone_user';
const STORAGE_ACCESS_TOKEN_KEY = 'techzone_access_token';

export const getAuthToken = (): string | null => {
  try {
    return localStorage.getItem(STORAGE_ACCESS_TOKEN_KEY);
  } catch {
    return null;
  }
};

export const setAuthToken = (token: string | null) => {
  try {
    if (token) {
      localStorage.setItem(STORAGE_ACCESS_TOKEN_KEY, token);
    } else {
      localStorage.removeItem(STORAGE_ACCESS_TOKEN_KEY);
    }
  } catch {
    // ignore storage errors
  }
};

export const getCurrentUser = (): UserAccount | null => {
  try {
    const raw = localStorage.getItem(STORAGE_CURRENT_USER_KEY);
    if (raw) return JSON.parse(raw);
    return null;
  } catch {
    return null;
  }
};

export const setCurrentUser = (user: UserAccount | null) => {
  try {
    if (user) {
      localStorage.setItem(STORAGE_CURRENT_USER_KEY, JSON.stringify(user));
      if (user.token) {
        setAuthToken(user.token);
      }
    } else {
      localStorage.removeItem(STORAGE_CURRENT_USER_KEY);
      setAuthToken(null);
    }
  } catch {
    // ignore storage errors
  }
};

export const logoutUser = () => {
  setCurrentUser(null);
};

export const registerUser = async (data: {
  name: string;
  email: string;
  phone: string;
  password?: string;
  businessType: string;
  storeName?: string;
}): Promise<UserAccount> => {
  const cleanEmail = data.email.trim().toLowerCase();
  const cleanName = data.name.trim();
  const cleanStoreName = (data.storeName || `متجر ${cleanName}`).trim();
  const password = (data.password || '').trim();

  if (password.length < 6) {
    throw new Error('كلمة المرور يجب أن تكون 6 أحرف على الأقل.');
  }

  const res = await fetch(`${API_BASE_URL}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email: cleanEmail,
      password,
      full_name: cleanName || 'تاجر جديد',
      phone: data.phone.trim(),
      store_name: cleanStoreName,
      business_type: data.businessType || 'تجارة عامة',
    }),
  });

  if (!res.ok) {
    const errJson = await res.json().catch(() => ({}));
    if (errJson.detail && String(errJson.detail).includes('مسجل بالفعل')) {
      throw new Error('البريد الإلكتروني مسجل بالفعل، يرجى تسجيل الدخول.');
    }
    throw new Error(errJson.detail || 'فشل إنشاء الحساب');
  }

  const authData = await res.json();
  const token = authData.access_token;
  setAuthToken(token);

  const user: UserAccount = {
    id: authData.user.id,
    name: authData.user.full_name,
    email: authData.user.email,
    phone: authData.user.phone || data.phone.trim(),
    businessType: data.businessType || 'electronics',
    storeName: authData.store?.name || cleanStoreName,
    tenantId: authData.user.tenant_id,
    role: authData.user.role,
    token,
    createdAt: new Date().toISOString(),
  };

  setCurrentUser(user);
  return user;
};

export const loginUser = async (email: string, password?: string): Promise<UserAccount> => {
  const cleanEmail = email.trim().toLowerCase();
  const pwd = password || '';

  const res = await fetch(`${API_BASE_URL}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email: cleanEmail,
      password: pwd,
    }),
  });

  if (!res.ok) {
    const errJson = await res.json().catch(() => ({}));
    throw new Error(errJson.detail || 'البريد الإلكتروني أو كلمة المرور غير صحيحة');
  }

  const authData = await res.json();
  const token = authData.access_token;
  setAuthToken(token);

  const user: UserAccount = {
    id: authData.user.id,
    name: authData.user.full_name,
    email: authData.user.email,
    phone: authData.user.phone || '',
    businessType: 'electronics',
    storeName: authData.store?.name || `متجر ${authData.user.full_name}`,
    tenantId: authData.user.tenant_id,
    role: authData.user.role,
    token,
    createdAt: new Date().toISOString(),
  };

  setCurrentUser(user);
  return user;
};

export const fetchUserProfile = async (): Promise<UserAccount | null> => {
  const token = getAuthToken();
  if (!token) {
    setCurrentUser(null);
    return null;
  }

  try {
    const authData = await apiFetch<any>('/auth/me');
    const user: UserAccount = {
      id: authData.user.id,
      name: authData.user.full_name,
      email: authData.user.email,
      phone: authData.user.phone || '',
      businessType: 'electronics',
      storeName: authData.store?.name || `متجر ${authData.user.full_name}`,
      tenantId: authData.user.tenant_id,
      role: authData.user.role,
      token: authData.access_token || token,
      createdAt: new Date().toISOString(),
    };
    setCurrentUser(user);
    return user;
  } catch {
    return null;
  }
};
