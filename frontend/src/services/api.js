/**
 * API client connecting directly to FastAPI backend on localhost:8000
 * Supports configurable VITE_API_BASE for production environments
 */
const API_BASE = (import.meta.env && import.meta.env.VITE_API_BASE) || 'http://localhost:8000';

export async function fetchHealth() {
  try {
    const res = await fetch(`${API_BASE}/health`, { signal: AbortSignal.timeout(3000) });
    if (!res.ok) throw new Error('Health check failed');
    return await res.json();
  } catch (err) {
    return { status: 'offline', error: err.message };
  }
}

export async function fetchCities() {
  try {
    const res = await fetch(`${API_BASE}/api/v1/cities`, { signal: AbortSignal.timeout(4000) });
    if (!res.ok) throw new Error('Failed to load cities');
    const data = await res.json();
    return data.cities || [];
  } catch (err) {
    console.warn('Using fallback city list due to:', err.message);
    return [
      'Gurgaon',
      'Mumbai',
      'Hyderabad',
      'Kolkata',
      'Central Mumbai Suburbs',
      'Mumbai Andheri-Dahisar',
      'South Mumbai',
      'Navi Mumbai',
      'Thane',
      'Kolkata South',
      'Kolkata North',
      'Kolkata East',
      'Secunderabad'
    ];
  }
}

export async function fetchLocalities(city, query = '') {
  try {
    const params = new URLSearchParams();
    if (city) params.append('city', city);
    if (query) params.append('q', query);
    const res = await fetch(`${API_BASE}/api/v1/localities?${params.toString()}`, { signal: AbortSignal.timeout(4000) });
    if (!res.ok) throw new Error('Failed to load localities');
    const data = await res.json();
    return data.localities || [];
  } catch (err) {
    console.warn('Localities fetch failed:', err.message);
    return [];
  }
}

export async function valuateProperty(payload) {
  const res = await fetch(`${API_BASE}/api/v1/valuate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(10000),
  });

  if (!res.ok) {
    const errData = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(Array.isArray(errData.detail) ? errData.detail.map(e => `${e.loc?.at(-1)}: ${e.msg}`).join('; ') : errData.detail || 'Valuation failed');
  }

  return await res.json();
}

export async function explainProperty(payload) {
    const res = await fetch(`${API_BASE}/api/v1/explain`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(10000),
    });

    if (!res.ok) {
      throw new Error('Explanation unavailable');
    }
    return res.json();
}
