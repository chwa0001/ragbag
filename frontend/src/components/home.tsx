import { useState, useRef, useEffect, useCallback } from 'react';
import {
  Box,
  TextField,
  Button,
  CircularProgress,
  Snackbar,
  Alert,
  Paper,
  Typography,
  Divider,
  Tooltip,
  Drawer,
} from '@mui/material';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  sources?: Array<{
    content: string;
    source: string;
    score: number;
   }>;
}

const API_BASE = import.meta.env.VITE_API_URL || '/api/v1';

export default function Chat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [uploadFileName, setUploadFileName] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [kbOpen, setKbOpen] = useState(false);
  const [kbLoading, setKbLoading] = useState(false);
  const [kbError, setKbError] = useState<string | null>(null);
  const [kb, setKb] = useState<{
    totalChunks: number;
    sourceCount: number;
    sources: Array<{ source: string; chunks: number }>;
  }>({ totalChunks: 0, sourceCount: 0, sources: [] });
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const fetchKb = useCallback(async () => {
    setKbLoading(true);
    setKbError(null);
    try {
      const response = await fetch(`${API_BASE}/knowledge-base`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Failed to load the knowledge base.');
      setKb({
        totalChunks: data.total_chunks ?? 0,
        sourceCount: data.source_count ?? 0,
        sources: Array.isArray(data.sources) ? data.sources : [],
      });
    } catch (err) {
      setKbError(err instanceof Error ? err.message : 'Unknown error');
    } finally {
      setKbLoading(false);
    }
  }, []);

  useEffect(() => {
    if (kbOpen) void fetchKb();
  }, [kbOpen, fetchKb]);

  const sendMessage = async () => {
    if (!input.trim() || loading) return;

    const userMessage: Message = { role: 'user', content: input.trim() };
    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(`${API_BASE}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: userMessage.content }),
       });

      if (!response.ok) throw new Error('Failed to get response');

      const data = await response.json();

      const assistantMessage: Message = {
        role: 'assistant',
        content: data.answer,
        sources: data.sources || [],
       };
      setMessages((prev) => [...prev, assistantMessage]);
     } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unknown error';
      setError(msg);
      setMessages((prev) =>
        prev.filter((m) => m !== userMessage)
       );
     } finally {
      setLoading(false);
     }
   };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
      }
    };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0];
    if (!selected) return;

    const allowed = ['.pdf', '.md'];
    const ext = '.' + selected.name.toLowerCase().split('.').pop();
    if (!allowed.includes(ext)) {
      setError('Only PDF and Markdown files are supported.');
      e.target.value = '';
      return;
    }

    setUploadFileName(selected.name);
    setUploading(true);
    setError(null);

    const form = new FormData();
    form.append('file', selected);

    try {
      const response = await fetch(`${API_BASE}/ingest`, {
        method: 'POST',
        body: form,
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || 'Upload failed');
      }

      if (data.status === 'error') {
        throw new Error(data.message || 'No documents were ingested.');
      }

      const info: Message = {
        role: 'assistant',
        content:
          `Uploaded "${selected.name}" and ingested it into the knowledge base ` +
          `(documents: ${data.documents_loaded}, chunks: ${data.chunks_created}).`,
      };
      setMessages((prev) => [...prev, info]);
      setUploadFileName(null);
      void fetchKb();
      setKbOpen(false);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unknown error';
      setError(msg);
      setUploadFileName(null);
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const avatarStyle = {
    width: 32,
    height: 32,
    borderRadius: '50%',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  };

  const robotAvatarBg = { ...avatarStyle, bgcolor: '#e3f2fd' };
  const userAvatarBg = { ...avatarStyle, bgcolor: '#e8eaf6' };
  const iconSize = 18;

  return (
    <Box sx={{ height: '100vh', display: 'flex', flexDirection: 'column', bgcolor: '#f5f5f5' }}>
        {/* Header */}
        <Paper elevation={0} sx={{ px: 3, py: 2, marginBottom: 1 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <Typography variant="h6" sx={{ fontWeight: 600 }}>
            Scan2Plan Assistant
            </Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
              <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.md"
              onChange={handleUpload}
              style={{ display: 'none' }}
              />
              <Tooltip title="Upload a PDF or Markdown document to the knowledge base">
                <span>
                  <Button
                  variant="outlined"
                  size="small"
                  disabled={uploading}
                  onClick={() => setKbOpen(true)}
                  startIcon={
                    uploading ? (
                      <CircularProgress size={14} sx={{ color: '#fff' }} />
                    ) : (
                      <svg width={iconSize} height={iconSize} fill="#1976d2" viewBox="0 0 24 24">
                        <path d="M19 13v6H5v-6H3v6c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2v-6h-2zM11 3.83l5.49 5.49c.78.78.2 2.05-.88 2.05H7.39c-1.08 0-1.65-1.27-.88-2.05L11 3.83z"/>
                      </svg>
                    )
                  }
                  sx={{ borderRadius: 3, color: 'text.primary' }}
                  >
                    {uploadFileName ? `Uploading ${uploadFileName}...` : 'Upload'}
                  </Button>
                </span>
              </Tooltip>
            </Box>
          </Box>
        </Paper>

       {/* Messages */}
       <Box
        sx={{
          flex: 1,
          overflow: 'auto',
          px: 2,
          pb: 2,
         }}
       >
         {messages.length === 0 && (
           <Box sx={{ display: 'flex', justifyContent: 'center', mt: 8 }}>
             <Typography variant="body1" color="text.secondary">
              Ask me anything about your documents
             </Typography>
           </Box>
         )}
         {messages.map((msg, i) => (
           <Box
            key={i}
            sx={{
              display: 'flex',
              justifyContent: msg.role === 'user' ? 'flex-end' : 'flex-start',
              mb: 2,
             }}
           >
             {msg.role === 'assistant' && (
               <div style={robotAvatarBg}>
                 <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="#1976d2">
                   <path d="M12 2a2 2 0 0 1 2 2c0 .74-.4 1.39-1 1.73V7h3a4 4 0 0 1 4 4v2a2 2 0 0 1-2 2h-1v2h2a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2h2v-2H8a2 2 0 0 1-2-2v-2a4 4 0 0 1 4-4h3V5.73A2 2 0 0 1 12 2zm-4 10a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm8 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2z"/>
                 </svg>
               </div>
             )}
             <Box sx={{ display: 'flex', alignItems: 'flex-start', maxWidth: '80%' }}>
               <Paper
                elevation={0}
                sx={{
                  p: 2,
                  borderRadius: 2,
                  bgcolor: msg.role === 'user' ? '#1976d2' : '#fff',
                  color: msg.role === 'user' ? '#fff' : 'text.primary',
                 }}
               >
                 <Typography variant="body1" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                   {msg.content}
                 </Typography>
                 {msg.sources && msg.sources.length > 0 && (
                   <>
                     <Divider sx={{ my: 1, opacity: msg.role === 'user' ? 0.2 : 0.1 }} />
                     {msg.sources.map((src, j) => (
                       <Typography
                        key={j}
                        variant="caption"
                        sx={{
                          display: 'block',
                          opacity: 0.7,
                          wordBreak: 'break-word',
                         }}
                       >
                         — {src.source} (score: {src.score.toFixed(2)})
                       </Typography>
                     ))}
                   </>
                 )}
               </Paper>
               {msg.role === 'user' && (
                 <div style={userAvatarBg}>
                   <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="#3949ab">
                     <path d="M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"/>
                   </svg>
                 </div>
               )}
             </Box>
             {msg.role === 'assistant' && (
               <div style={robotAvatarBg}>
                 <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="#1976d2">
                   <path d="M12 2a2 2 0 0 1 2 2c0 .74-.4 1.39-1 1.73V7h3a4 4 0 0 1 4 4v2a2 2 0 0 1-2 2h-1v2h2a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2h2v-2H8a2 2 0 0 1-2-2v-2a4 4 0 0 1 4-4h3V5.73A2 2 0 0 1 12 2zm-4 10a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm8 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2z"/>
                 </svg>
               </div>
             )}
           </Box>
         ))}
         {loading && (
           <Box sx={{ display: 'flex', justifyContent: 'flex-start', mb: 2 }}>
             <Box sx={{ display: 'flex', alignItems: 'flex-start', maxWidth: '80%' }}>
               <div style={robotAvatarBg}>
                 <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="#1976d2">
                   <path d="M12 2a2 2 0 0 1 2 2c0 .74-.4 1.39-1 1.73V7h3a4 4 0 0 1 4 4v2a2 2 0 0 1-2 2h-1v2h2a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2h2v-2H8a2 2 0 0 1-2-2v-2a4 4 0 0 1 4-4h3V5.73A2 2 0 0 1 12 2zm-4 10a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm8 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2z"/>
                 </svg>
               </div>
               <Paper elevation={0} sx={{ p: 2, borderRadius: 2, bgcolor: '#fff' }}>
                 <CircularProgress size={20} />
               </Paper>
             </Box>
           </Box>
         )}
         <div ref={messagesEndRef} />
       </Box>

       {/* Input */}
       <Paper
        elevation={0}
        sx={{ px: 2, py: 1, borderTop: '1px solid', borderColor: 'divider' }}
       >
         <Box sx={{ display: 'flex', gap: 1 }}>
           <TextField
            fullWidth
            multiline
            maxRows={4}
            placeholder="Type your question..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={loading}
            sx={{
               '& .MuiInputBase-root': { borderRadius: 3, bgcolor: '#fff' },
             }}
           />
           <Button
            variant="contained"
            onClick={sendMessage}
            disabled={loading || !input.trim()}
            sx={{
              borderRadius: 3,
              minWidth: 48,
              bgcolor: '#1976d2',
               '&:hover': { bgcolor: '#1565c0' },
               '&:disabled': { bgcolor: '#ccc' },
             }}
           >
             <svg width={iconSize} height={iconSize} fill="white" viewBox="0 0 24 24">
               <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/>
             </svg>
           </Button>
         </Box>
       </Paper>

        {/* Knowledge Base drawer */}
        <Drawer
        anchor="right"
        open={kbOpen}
        onClose={() => setKbOpen(false)}
        PaperProps={{ sx: { width: 360, p: 2.5 } }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
            <Typography variant="h6" fontWeight={600}>
              Knowledge Base
            </Typography>
            <Button
            size="small"
            startIcon={<CircularProgress size={14} sx={{ color: '#1976d2' }} />}
            onClick={() => fileInputRef.current?.click()}
            sx={{ color: '#1976d2' }}
            >
              Add document
            </Button>
          </Box>
          {kbLoading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', py: 4 }}>
              <CircularProgress size={28} />
            </Box>
          ) : kbError ? (
            <Alert severity="error" sx={{ borderRadius: 2 }}>
              {kbError}
            </Alert>
          ) : kb.sources.length === 0 ? (
            <Typography variant="body2" color="text.secondary" sx={{ py: 3, textAlign: 'center' }}>
              No documents yet. Click “Add document” to ingest a PDF or Markdown file.
            </Typography>
          ) : (
            <>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1 }}>
                {kb.sourceCount} source(s) · {kb.totalChunks} chunk(s)
              </Typography>
              <Divider sx={{ mb: 1 }} />
              <Box sx={{ maxHeight: '60vh', overflow: 'auto' }}>
                {kb.sources.map((src) => (
                  <Box
                  key={src.source}
                  sx={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    gap: 2,
                    py: 1,
                    borderBottom: '1px solid',
                    borderColor: 'divider',
                    }}
                  >
                    <Typography variant="body2" noWrap>
                      {src.source}
                    </Typography>
                    <Typography variant="caption" color="text.secondary" sx={{ flexShrink: 0 }}>
                      {src.chunks} chunk(s)
                    </Typography>
                  </Box>
                ))}
              </Box>
            </>
          )}
        </Drawer>
        {/* Error Snackbar */}
        <Snackbar open={!!error} autoHideDuration={5000} onClose={() => setError(null)}>
         <Alert severity="error" onClose={() => setError(null)}>
           {error}
         </Alert>
       </Snackbar>
     </Box>
   );
}
