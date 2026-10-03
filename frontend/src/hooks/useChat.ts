import { useCallback, useEffect, useRef, useState } from 'react';
import { API_BASE, type ChatEvent, type Message } from '../types';

export function useChat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const assistantIndexRef = useRef<number>(-1);
  const messagesRef = useRef<Message[]>([]);
  const abortRef = useRef<AbortController | null>(null);
  const cancelledRef = useRef(false);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  const sendMessage = useCallback(
    async (text: string, spaceId: number | null) => {
      if (!text.trim() || loading || spaceId == null) return;

    const now = Date.now();
    const userMessage: Message = { role: 'user', content: text.trim(), timestamp: now };
    const assistantMessage: Message = { role: 'assistant', content: '', pending: true };
    setMessages((prev) => {
      const next = [...prev, userMessage, assistantMessage];
      assistantIndexRef.current = next.length - 1;
      return next;
      });
    setLoading(true);
    setError(null);
    cancelledRef.current = false;

    const patchAssistant = (updater: (m: Message) => Message) =>
      setMessages((prev) =>
          prev.map((m, i) => (i === assistantIndexRef.current ? updater(m) : m)),
        );

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const history = messagesRef.current
          .filter((m) => m.content.trim() && !m.pending)
          .map((m) => ({ role: m.role, content: m.content }));
      const response = await fetch(
          `${API_BASE}/chat?space_id=${encodeURIComponent(spaceId)}`,
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: userMessage.content, history }),
            signal: controller.signal,
          },
        );

      if (!response.ok) throw new Error('Failed to get response');
      if (!response.body) throw new Error('Empty response stream');

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { value, done } = await reader.read();
        if (value) {
          buffer += decoder.decode(value, { stream: true });

          let newlineIdx: number;
          while ((newlineIdx = buffer.indexOf('\n')) !== -1) {
            const line = buffer.slice(0, newlineIdx).trim();
            buffer = buffer.slice(newlineIdx + 1);
            if (!line) continue;
            patchAssistant(handleEvent(line));
           }
        }
        if (done) break;
       }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          if (!cancelledRef.current) {
            setMessages((prev) =>
             prev
                  .map((m) => (m === assistantMessage ? { ...m, pending: false } : m))
                  .filter((m) => !(m === assistantMessage && !m.content.trim())),
            );
          }
          return;
        }
      setError(err instanceof Error ? err.message : 'Unknown error');
      setMessages((prev) => prev.filter((m) => m !== userMessage && m !== assistantMessage));
     } finally {
      abortRef.current = null;
      assistantIndexRef.current = -1;
      setLoading(false);
     }
    }, [loading]);

  const stopGeneration = useCallback(() => {
    const idx = assistantIndexRef.current;
    assistantIndexRef.current = -1;
    cancelledRef.current = true;
    abortRef.current?.abort();
    abortRef.current = null;
    setMessages((prev) =>
      prev
        .map((m, i) => (i === idx ? { ...m, pending: false } : m))
        .filter((m, i) => !(i === idx && !m.content.trim())),
    );
    setLoading(false);
  }, []);

  const addMessage = useCallback((message: Message) => {
    setMessages((prev) => [...prev, message]);
   }, []);

  const clearMessages = useCallback(() => {
    assistantIndexRef.current = -1;
    setMessages([]);
   }, []);

  const clearError = useCallback(() => setError(null), []);

  return { messages, loading, error, sendMessage, stopGeneration, addMessage, clearMessages, clearError };
}

function handleEvent(line: string): (m: Message) => Message {
  let event: ChatEvent;
  try {
    event = JSON.parse(line);
  } catch {
    return (m) => m;
  }

    switch (event.type) {
     case 'sources':
       return (m) => ({ ...m, sources: event.sources });
     case 'thinking':
       return (m) => ({ ...m, thinking: (m.thinking ?? '') + event.content });
     case 'token':
      return (m) => ({
        ...m,
        content: m.content + event.content,
        pending: false,
        timestamp: m.timestamp ?? Date.now(),
      });
    case 'blocked':
      return (m) => ({ ...m, content: event.message, pending: false });
    case 'replace':
      return (m) => ({ ...m, content: event.message, pending: false });
    case 'error':
      return (m) => ({ ...m, content: event.message, pending: false });
    case 'done':
      return (m) => ({ ...m, pending: false });
    default:
      return (m) => m;
   }
}
