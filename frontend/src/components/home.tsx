import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  Box,
  TextField,
  Button,
  Snackbar,
  Alert,
  Paper,
  Typography,
  Tooltip,
  IconButton,
  Drawer,
  LinearProgress,
  useMediaQuery,
} from '@mui/material';
import { useTheme } from '@mui/material/styles';
import SendIcon from '@mui/icons-material/Send';
import StopCircleOutlinedIcon from '@mui/icons-material/StopCircleOutlined';
import DeleteIcon from '@mui/icons-material/Delete';
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward';
import MenuIcon from '@mui/icons-material/Menu';
import MessageBubble from './MessageBubble';
import KnowledgeBasePanel from './KnowledgeBasePanel';
import SkillsPanel from './SkillsPanel';
import Sidebar from './Sidebar';
import { useChat } from '../hooks/useChat';
import { useKnowledgeBase } from '../hooks/useKnowledgeBase';
import { useSkills } from '../hooks/useSkills';
import { useSpaces } from '../hooks/useSpaces';
import type { Message } from '../types';

const SUGGESTED_PROMPTS = [
  'What documents are in my knowledge base?',
  'Summarize the key points from my uploaded files.',
  'List the skills available in this space.',
  'Help me prepare a brief based on my documentation.',
];

export default function Chat() {
  const [input, setInput] = useState('');
  const [selectedSpaceId, setSelectedSpaceId] = useState<number | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [showScrollBtn, setShowScrollBtn] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const didInitSpace = useRef(false);

  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('md'));

  const spaces = useSpaces();

  const {
    messages,
    loading,
    error: chatError,
    sendMessage,
    stopGeneration,
    addMessage,
    clearMessages,
    clearError,
   } = useChat();

  const kb = useKnowledgeBase(selectedSpaceId);
  const skills = useSkills(selectedSpaceId);

  useLayoutEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
     if (didInitSpace.current) return;
     if (spaces.spaces.length > 0) {
       setSelectedSpaceId(spaces.spaces[0].id);
       didInitSpace.current = true;
      }
     }, [spaces.spaces, selectedSpaceId]);

  useEffect(() => {
    if (
      didInitSpace.current &&
      selectedSpaceId != null &&
      !spaces.spaces.some((s) => s.id === selectedSpaceId)
    ) {
       setSelectedSpaceId(spaces.spaces.length > 0 ? spaces.spaces[0].id : null);
       }
     }, [spaces.spaces, selectedSpaceId]);

  const handleScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    setShowScrollBtn(distanceFromBottom > 240);
  };

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  const handleUpload = (file: File) =>
    kb.upload(file).then((result) => {
      if (result.ok) {
        addMessage({
          role: 'assistant',
          content:
            `Uploaded "${result.fileName}" into space "${
              spaces.spaces.find((s) => s.id === selectedSpaceId)?.name ?? 'the selected space'
            }" ` +
            `(documents: ${result.documentsLoaded}, chunks: ${result.chunksCreated}).`,
          timestamp: Date.now(),
        });
      }
    });

  const handleSend = () => {
    if (selectedSpaceId == null) {
      spaces.setError('Select a space before asking a question.');
      return;
    }
    void sendMessage(input, selectedSpaceId);
    setInput('');
  };

  const handleSpaceSelect = (id: number | null) => {
    setSelectedSpaceId(id);
    if (isMobile) setMobileNavOpen(false);
  };

  const error = chatError || kb.error || skills.error || spaces.error;
  const clearErrorAll = () => {
    clearError();
    kb.setError(null);
    skills.setError(null);
    spaces.setError(null);
  };

  const sidebar = (
     <Sidebar
        spaces={spaces.spaces}
        selectedId={selectedSpaceId}
        loading={spaces.loading}
        submitting={spaces.submitting}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
        onSelect={handleSpaceSelect}
      onCreate={(name, description) => spaces.createSpace({ name, description })}
      onDelete={(id) => spaces.deleteSpace(id)}
      onOpenKnowledgeBase={() => kb.openDrawer()}
      onOpenSkills={() => skills.openDrawer()}
      kbCount={kb.data.sourceCount}
      skillCount={skills.skills.length}
    />
  );

  return (
    <Box sx={{ height: '100vh', display: 'flex', bgcolor: 'background.default' }}>
      {isMobile ? null : sidebar}

      {isMobile ? (
        <Drawer
          anchor="left"
          open={mobileNavOpen}
          onClose={() => setMobileNavOpen(false)}
          slotProps={{ paper: { sx: { width: 280 } } }}
        >
          {sidebar}
        </Drawer>
      ) : null}

      <Box sx={{ display: 'flex', flexDirection: 'column', flex: 1, minWidth: 0 }}>
        <Paper elevation={0} sx={{ px: 2, py: 1.5 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0, flex: 1 }}>
              {isMobile ? (
                <IconButton size="small" onClick={() => setMobileNavOpen(true)} aria-label="Open navigation">
                  <MenuIcon />
                </IconButton>
              ) : null}
              <Box sx={{ minWidth: 0 }}>
                <Typography variant="subtitle2" sx={{ fontWeight: 600, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {spaces.spaces.find((s) => s.id === selectedSpaceId)?.name ?? 'No space selected'}
                </Typography>
                <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                  {kb.data.sourceCount > 0 ? `${kb.data.sourceCount} source(s) · ${kb.data.totalChunks} chunks` : 'Ask me anything — I search your documents when needed.'}
                </Typography>
              </Box>
            </Box>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                {messages.length > 0 ? (
                  <Tooltip title="New chat" placement="bottom">
                    <IconButton
                      size="small"
                      onClick={clearMessages}
                      aria-label="New chat"
                    >
                      <DeleteIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                ) : null}
              </Box>
          </Box>
          {loading ? <LinearProgress sx={{ mt: 1 }} /> : null}
        </Paper>

        <Box
          ref={scrollContainerRef}
          onScroll={handleScroll}
          sx={{ flex: 1, overflow: 'auto', px: 2, py: 2, position: 'relative' }}
        >
          {messages.length === 0 ? (
            <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center', mt: 8, gap: 2 }} className="empty-state">
              <Typography variant="h5" sx={{ fontWeight: 600 }}>
                How can I help you?
              </Typography>
              <Typography variant="body2" color="text.secondary">
                {selectedSpaceId == null
                  ? 'Select or create a space to start.'
                  : 'Ask me anything about your documents, or try a suggestion below.'}
              </Typography>
              {selectedSpaceId != null ? (
                <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 1.5, width: '100%', maxWidth: 640, mt: 2 }}>
                  {SUGGESTED_PROMPTS.map((p) => (
                    <Box
                      key={p}
                      role="button"
                      tabIndex={0}
                      onClick={() => setInput(p)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setInput(p);
                        }
                      }}
                      aria-label={`Use suggestion: ${p}`}
                      sx={{
                        border: '1px solid',
                        borderColor: 'divider',
                        borderRadius: 2,
                        p: 1.5,
                        cursor: 'pointer',
                        transition: 'border-color 0.15s, background-color 0.15s',
                        '&:hover': { borderColor: 'primary.main', bgcolor: 'action.hover' },
                        '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main' },
                      }}
                    >
                      <Typography variant="body2">{p}</Typography>
                    </Box>
                  ))}
                </Box>
              ) : null}
            </Box>
          ) : null}

          {messages.map((msg: Message, i) => (
            <MessageBubble key={i} message={msg} />
          ))}
          <div ref={messagesEndRef} />
        </Box>

        {showScrollBtn ? (
          <Box sx={{ position: 'absolute', bottom: 96, right: 32, zIndex: 5 }} className="scroll-btn">
            <Tooltip title="Scroll to latest">
              <Button
                variant="contained"
                onClick={scrollToBottom}
                sx={{
                  borderRadius: '50%',
                  width: 48,
                  height: 48,
                  minWidth: 48,
                  p: 0,
                  boxSizing: 'border-box',
                  boxShadow: 4,
                  bgcolor: 'background.paper',
                  color: 'text.primary',
                  border: '1px solid',
                  borderColor: 'divider',
                }}
                aria-label="Scroll to latest"
              >
                <ArrowDownwardIcon />
              </Button>
            </Tooltip>
          </Box>
        ) : null}

        <Paper elevation={0} sx={{ px: 2, py: 1.5, borderTop: '1px solid', borderColor: 'divider' }}>
          <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-end' }}>
            <TextField
              fullWidth
              multiline
              maxRows={4}
              placeholder={selectedSpaceId == null ? 'Select a space first…' : 'Type your question…  (Enter to send, Shift+Enter for newline)'}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              disabled={loading || kb.uploading}
              sx={{
                '& .MuiInputBase-root': {
                  borderRadius: 3,
                  bgcolor: 'background.paper',
                  color: 'text.primary',
                },
                '& .MuiOutlinedInput-notchedOutline': { border: '1px solid', borderColor: 'divider' },
                '& .MuiOutlinedInput-root:focus .MuiOutlinedInput-notchedOutline': { borderColor: 'primary.main' },
              }}
            />
              {loading ? (
                <Tooltip title="Stop generating" placement="top">
                  <IconButton
                   onClick={stopGeneration}
                   aria-label="Stop generating"
                   sx={{
                     borderRadius: 2,
                     bgcolor: 'error.main',
                     color: '#fff',
                     '&:hover': { bgcolor: 'error.dark' },
                     mt: 0.5,
                    }}
                  >
                    <StopCircleOutlinedIcon fontSize="small" />
                  </IconButton>
                </Tooltip>
              ) : (
                <IconButton
                 onClick={handleSend}
                 disabled={kb.uploading || !input.trim() || selectedSpaceId == null}
                 aria-label="Send message"
                 sx={{
                   borderRadius: 2,
                   bgcolor: 'primary.main',
                   color: '#fff',
                   '&:hover': { bgcolor: 'primary.dark' },
                   '&:disabled': { bgcolor: 'action.disabledBackground', color: 'text.disabled' },
                   mt: 0.5,
                  }}
                >
                  <SendIcon />
                </IconButton>
              )}
          </Box>
        </Paper>
      </Box>

      <KnowledgeBasePanel
        open={kb.open}
        loading={kb.loading}
        error={kb.error}
        data={kb.data}
        uploading={kb.uploading}
        uploadFileName={kb.uploadFileName}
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

      <Snackbar open={!!error} autoHideDuration={6000} onClose={clearErrorAll}>
        <Alert severity="error" onClose={clearErrorAll}>
          {error}
        </Alert>
      </Snackbar>
    </Box>
  );
}
