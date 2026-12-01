export type User = {id: string; name: string; email: string};
export type Briefing = {
  id: string; title: string; topic: string; daily_time: string; timezone: string;
  voice: string; is_active: boolean; next_run_at: string | null; created_at: string;
};
export type Source = {title: string; url: string; published_at: string | null; excerpt: string};
export type Episode = {
  id: string; briefing_id: string; briefing_title: string; title: string;
  status: 'queued'|'researching'|'writing'|'synthesizing'|'ready'|'failed';
  scheduled_for: string; created_at: string; completed_at: string | null;
  duration_seconds: number | null; script: string | null; sources: Source[];
  audio_url: string | null; error: string | null;
  delivery_status: 'pending'|'sent'|'failed'|'disabled'; delivery_error: string | null; is_demo: boolean;
};
export type SystemStatus = {demo_mode: boolean; providers: {research: boolean; writing: boolean; tts: boolean; email: boolean}};

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api${path}`, {...options, credentials: 'same-origin',
    headers: {'Content-Type':'application/json',...options.headers}});
  if (!response.ok) {
    let message = `Request failed (${response.status}). Please try again.`;
    try { const body = await response.json(); if(typeof body.detail === 'string') message = body.detail;
      else if(Array.isArray(body.detail)) message = body.detail.map((x: {msg:string})=>x.msg).join('. ');
    } catch { /* keep the readable status error */ }
    throw new Error(message);
  }
  if(response.status === 204) return undefined as T;
  return response.json();
}
