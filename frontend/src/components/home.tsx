import { useEffect, useState, useRef } from 'react';
import {
  Box,
  TextField,
  Button,
  CircularProgress,
  Snackbar,
  Alert,
  Paper,
  Typography,
  Tooltip,
} from '@mui/material';
import SendIcon from '@mui/icons-material/Send';
import MessageBubble from './MessageBubble';
import KnowledgeBasePanel from './KnowledgeBasePanel';
import SkillsPanel from './SkillsPanel';
import { useChat } from '../hooks/useChat';
import { useKnowledgeBase } from '../hooks/useKnowledgeBase';
import { useSkills } from '../hooks/useSkills';
import type { Message } from '../types';

export default function Chat() {
  const [input, setInput] = useState('');
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const {
    messages,
    loading,
    error: chatError,
    sendMessage,
    addMessage,
    clearError,
  } = useChat();

  const kb = useKnowledgeBase();
  const skills = useSkills();

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleUpload = (file: File) =>
    kb.upload(file).then((result) => {
      if (result.ok) {
        addMessage({
          role: 'assistant',
          content:
           `Uploaded "${result.fileName}" and ingested it into the knowledge base ` +
           `(documents: ${result.documentsLoaded}, chunks: ${result.chunksCreated}).`,
          });
        }
      });

  const error = chatError || kb.error || skills.error;
  const clearErrorAll = () => {
    clearError();
    kb.setError(null);
    skills.setError(null);
    };

  return (
      <Box sx={{ height: '100vh', display: 'flex', flexDirection: 'column', bgcolor: 'background.default' }}>
        <Paper elevation={0} sx={{ px: 3, py: 2, marginBottom: 1 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <Typography variant="h6" sx={{ fontWeight: 600 }}>
              My Assistant
            </Typography>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <Tooltip title="View and save Agent Skills (stored as SKILL.md)">
                  <span>
                    <Button
                    variant="outlined"
                    size="small"
                    onClick={skills.openDrawer}
                    sx={{ borderRadius: 3, color: 'text.primary' }}
                   >
                    Skills
                   </Button>
                  </span>
                </Tooltip>
                <Tooltip title="Upload a PDF or Markdown document to the knowledge base">
                  <span>
                    <Button
                    variant="outlined"
                    size="small"
                    disabled={kb.uploading}
                    onClick={kb.openDrawer}
                    startIcon={
                      kb.uploading ? (
                         <CircularProgress size={14} sx={{ color: '#fff' }} />
                       ) : (
                         <SendIcon/>
                       )
                    }
                    sx={{ borderRadius: 3, color: 'text.primary' }}
                   >
                    {kb.uploadFileName ? `Uploading ${kb.uploadFileName}...` : 'Upload'}
                   </Button>
                  </span>
                </Tooltip>
              </Box>
          </Box>
        </Paper>

        <Box sx={{ flex: 1, overflow: 'auto', px: 2, pb: 2 }}>
          {messages.length === 0 && (
            <Box sx={{ display: 'flex', justifyContent: 'center', mt: 8 }}>
              <Typography variant="body1" color="text.secondary">
                Ask me anything about your documents
              </Typography>
            </Box>
        )}
          {messages.map((msg: Message, i) => (
             <MessageBubble key={i} message={msg} />
           ))}
          <div ref={messagesEndRef} />
        </Box>

        <Paper elevation={0} sx={{ px: 2, py: 1, borderTop: '1px solid', borderColor: 'divider' }}>
          <Box sx={{ display: 'flex', gap: 1 }}>
            <TextField
             fullWidth
             multiline
             maxRows={4}
             placeholder="Type your question..."
             value={input}
             onChange={(e) => setInput(e.target.value)}
             onKeyDown={(e) => {
               if (e.key === 'Enter' && !e.shiftKey) {
                 e.preventDefault();
                 void sendMessage(input);
                 setInput('');
               }
             }}
             disabled={loading || kb.uploading}
              sx={{ '& .MuiInputBase-root': { borderRadius: 3, bgcolor: 'background.paper', color: 'text.primary' } }}
            />
            <Button
             variant="contained"
             onClick={() => {
               void sendMessage(input);
               setInput('');
             }}
             disabled={loading || kb.uploading || !input.trim()}
             sx={{
               borderRadius: 3,
               minWidth: 48,
               bgcolor: '#1976d2',
               '&:hover': { bgcolor: '#1565c0' },
               '&:disabled': { bgcolor: '#ccc' },
             }}
            >
              <svg width={18} height={18} fill="white" viewBox="0 0 24 24">
                <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
              </svg>
            </Button>
          </Box>
        </Paper>

          <KnowledgeBasePanel
           open={kb.open}
           loading={kb.loading}
           error={kb.error}
           data={kb.data}
           onClose={kb.closeDrawer}
           onUpload={handleUpload}
          />

          <SkillsPanel
           open={skills.open}
           loading={skills.loading}
           error={skills.error}
           skills={skills.skills}
           submitting={skills.submitting}
           viewing={skills.viewing}
           viewingLoading={skills.viewingLoading}
           onClose={skills.closeDrawer}
           onView={skills.viewSkill}
           onClearViewing={skills.clearViewing}
           onAdd={skills.addSkill}
          />

          <Snackbar open={!!error} autoHideDuration={5000} onClose={clearErrorAll}>
           <Alert severity="error" onClose={clearErrorAll}>
             {error}
           </Alert>
         </Snackbar>
      </Box>
    );
}
