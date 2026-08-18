export interface SourceDoc {
  content: string;
  source: string;
  score: number;
  page?: number;
}

export interface Message {
  role: 'user' | 'assistant';
  content: string;
  sources?: SourceDoc[];
}

export interface KnowledgeBase {
  totalChunks: number;
  sourceCount: number;
  sources: Array<{ source: string; chunks: number }>;
}

export const API_BASE = import.meta.env.VITE_API_URL || '/api/v1';
