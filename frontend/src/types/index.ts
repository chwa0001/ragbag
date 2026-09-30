export interface SourceDoc {
  content: string;
  source: string;
  score: number;
  page?: number;
}

export interface Message {
  role: 'user' | 'assistant';
  content: string;
  thinking?: string;
  sources?: SourceDoc[];
  timestamp?: number;
  pending?: boolean;
}

export interface ChatHistoryMessage {
  role: 'user' | 'assistant';
  content: string;
}

export type ChatEvent =
   | { type: 'sources'; sources: SourceDoc[] }
   | { type: 'thinking'; content: string }
   | { type: 'token'; content: string }
   | { type: 'blocked'; message: string }
   | { type: 'replace'; message: string }
   | { type: 'error'; message: string }
   | { type: 'done' };

export interface KnowledgeBase {
  totalChunks: number;
  sourceCount: number;
  sources: Array<{ source: string; chunks: number }>;
}

export interface SkillSummary {
  name: string;
  description: string;
  license?: string | null;
  compatibility?: string | null;
}

export interface SkillDetail extends SkillSummary {
  body: string;
}

export interface SkillCreate {
  name: string;
  description: string;
  body?: string;
  license?: string | null;
  compatibility?: string | null;
}

export interface SkillList {
  total: number;
  skills: SkillSummary[];
}

export interface Space {
  id: number;
  name: string;
  description: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface SpaceCreate {
  name: string;
  description?: string | null;
}

export interface SpaceList {
  total: number;
  spaces: Space[];
}

export const API_BASE = import.meta.env.VITE_API_URL || '/api/v1';
