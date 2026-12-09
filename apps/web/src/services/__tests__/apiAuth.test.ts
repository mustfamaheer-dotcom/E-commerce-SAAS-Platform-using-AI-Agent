import { describe, it, expect, vi, beforeEach } from 'vitest';
import { apiFetch } from '../api';
import { loginUser, registerUser } from '../auth';

describe('apiFetch & auth service', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('attaches Bearer token and JSON Content-Type for standard requests', async () => {
    localStorage.setItem('techzone_access_token', 'jwt-123');
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ ok: true }),
    });
    vi.stubGlobal('fetch', mockFetch);

    const res = await apiFetch('/products');
    expect(res).toEqual({ ok: true });
    const [, init] = mockFetch.mock.calls[0];
    expect(init.headers.Authorization).toBe('Bearer jwt-123');
    expect(init.headers['Content-Type']).toBe('application/json');
  });

  it('skips Content-Type header for FormData uploads', async () => {
    localStorage.setItem('techzone_access_token', 'jwt-123');
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-type': 'application/json' }),
      json: async () => ({ uploaded: true }),
    });
    vi.stubGlobal('fetch', mockFetch);

    const fd = new FormData();
    fd.append('file', new Blob(['x']), 'logo.png');
    await apiFetch('/stores/me/logo', { method: 'POST', body: fd });
    const [, init] = mockFetch.mock.calls[0];
    expect(init.headers['Content-Type']).toBeUndefined();
    expect(init.headers.Authorization).toBe('Bearer jwt-123');
  });

  it('clears stored auth and dispatches unauthorized event on 401', async () => {
    localStorage.setItem('techzone_access_token', 'stale-jwt');
    localStorage.setItem('techzone_user', '{"id":"u1"}');
    const listener = vi.fn();
    window.addEventListener('techzone:unauthorized', listener);

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        statusText: 'Unauthorized',
        text: async () => 'Unauthorized',
      })
    );

    await expect(apiFetch('/orders')).rejects.toThrow();
    expect(localStorage.getItem('techzone_access_token')).toBeNull();
    expect(localStorage.getItem('techzone_user')).toBeNull();
    expect(listener).toHaveBeenCalledTimes(1);
    window.removeEventListener('techzone:unauthorized', listener);
  });

  it('loginUser rejects on 401 without demo bypass', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: async () => ({ detail: 'Invalid credentials' }),
      })
    );
    await expect(loginUser('owner@moustafatech.eg', 'wrong')).rejects.toThrow('Invalid credentials');
    expect(localStorage.getItem('techzone_access_token')).toBeNull();
  });

  it('registerUser rejects on backend failure without fabricating fallback user', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('Network down')));
    await expect(
      registerUser({
        name: 'Test',
        email: 'test@example.com',
        phone: '01000000000',
        password: 'Password@123',
        businessType: 'electronics',
      })
    ).rejects.toThrow('Network down');
    expect(localStorage.getItem('techzone_user')).toBeNull();
  });
});
