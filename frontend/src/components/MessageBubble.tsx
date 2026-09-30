import { useState } from 'react';
import { Box, Paper, Typography, Divider, IconButton, Button } from '@mui/material';
import ContentCopyIcon from '@mui/icons-material/ContentCopy';
import CheckIcon from '@mui/icons-material/Check';
import SmartToyIcon from '@mui/icons-material/SmartToy';
import FaceIcon from '@mui/icons-material/Face';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import ExpandLessIcon from '@mui/icons-material/ExpandLess';
import LightbulbIcon from '@mui/icons-material/Lightbulb';
import type { Message } from '../types';

const avatarStyle = {
  width: 32,
  height: 32,
  borderRadius: '50%',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  flexShrink: 0,
  color: '#fff',
} as const;

function RobotAvatar() {
  return (
     <div style={{ ...avatarStyle, background: 'linear-gradient(135deg,#42a5f5,#1e88e5)' }}>
    <SmartToyIcon style={{ fontSize: 18 }} />
    </div>
   );
}

function UserAvatar() {
  return (
     <div style={{ ...avatarStyle, background: 'linear-gradient(135deg,#7e57c2,#5e35b1)' }}>
    <FaceIcon style={{ fontSize: 18 }} />
    </div>
   );
}

function TypingIndicator() {
  return (
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, py: 1 }} aria-label="Generating response">
        {[0, 1, 2].map((i) => (
          <Box
          key={i}
          sx={{
            width: 8,
            height: 8,
            borderRadius: '50%',
            bgcolor: 'text.secondary',
            animation: 'msg-typing 1.2s infinite ease-in-out',
            animationDelay: `${i * 0.15}s`,
            }}
          />
        ))}
        <style>{`
          @keyframes msg-typing {
            0%, 80%, 100% { transform: translateY(0); opacity: 0.4; }
            40% { transform: translateY(-5px); opacity: 1; }
          }
        `}</style>
      </Box>
    );
}

function formatTime(ts?: number): string {
  if (!ts) return '';
  const d = new Date(ts);
  return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
}

export default function MessageBubble({ message }: { message: Message }) {
  const isAssistant = message.role === 'assistant';
  const hasSources = !!message.sources && message.sources.length > 0;
  const isTyping = isAssistant && message.pending && message.content === '';
  const hasThinking = !!message.thinking && message.thinking.length > 0;
  const [showThinking, setShowThinking] = useState(false);
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
     } catch { /* clipboard unavailable */ }
   };

  return (
     <Box
    sx={{
     display: 'flex',
     justifyContent: isAssistant ? 'flex-start' : 'flex-end',
     mb: 2,
    }}
    >
      {isAssistant && <RobotAvatar />}
      <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: isAssistant ? 'flex-start' : 'flex-end', maxWidth: '80%' }}>
        <Paper
          elevation={0}
          sx={{
            p: 2,
            borderRadius: 3,
            bgcolor: isAssistant ? 'background.paper' : 'primary.main',
            color: isAssistant ? 'text.primary' : '#fff',
            boxShadow: '0 1px 2px rgba(0,0,0,0.15)',
            }}
           >
            {hasThinking ? (
             <Box sx={{ mb: 1.5 }}>
               <Button
                size="small"
                onClick={() => setShowThinking((v) => !v)}
                aria-expanded={showThinking}
                aria-label={showThinking ? 'Hide thought process' : 'Show thought process'}
                sx={{
                 textTransform: 'none',
                 gap: 0.5,
                 fontSize: 12,
                 color: 'text.secondary',
                 py: 0,
                }}
               >
                <LightbulbIcon sx={{ fontSize: 14 }} />
                Thought process
                {showThinking ? (
                  <ExpandLessIcon sx={{ fontSize: 16 }} />
                ) : (
                  <ExpandMoreIcon sx={{ fontSize: 16 }} />
                )}
               </Button>
               {showThinking ? (
                 <Box
                  sx={{
                   mt: 0.75,
                   p: 1.25,
                   borderRadius: 1.5,
                   bgcolor: 'action.hover',
                   border: '1px solid',
                   borderColor: 'divider',
                  }}
                 >
                  <Typography
                   variant="body2"
                   sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: 'text.secondary', fontStyle: 'italic' }}
                  >
                    {message.thinking}
                  </Typography>
                </Box>
               ) : null}
            </Box>
           ) : null}
            {isTyping ? (
             <TypingIndicator />
           ) : (
             <Typography variant="body1" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
               {message.content}
             </Typography>
           )}
           {hasSources ? (
             <>
               <Divider sx={{ my: 1, opacity: 0.15 }} />
               <Box sx={{ display: 'flex', flexDirection: 'column', gap: 0.5 }}>
                 {message.sources!.map((src, j) => (
                   <Box key={j} sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                     <Box
                      sx={{
                        width: 6,
                        height: 6,
                        borderRadius: '50%',
                        bgcolor: src.score >= 0.7 ? '#66bb6a' : src.score >= 0.4 ? '#ffca28' : '#ef5350',
                        flexShrink: 0,
                       }}
                      title={`Relevance ${(src.score * 100).toFixed(0)}%`}
                    />
                     <Typography variant="caption" sx={{ color: 'text.secondary', wordBreak: 'break-word' }}>
                       {src.source}{src.page != null ? ` (p.${src.page})` : ''}
                     </Typography>
                   </Box>
                 ))}
               </Box>
             </>
           ) : null}
         </Paper>
         {!isTyping && message.content ? (
           <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mt: 0.25 }}>
             <Typography variant="caption" sx={{ color: 'text.disabled', fontSize: 10 }}>
               {formatTime(message.timestamp)}
             </Typography>
             <IconButton
              size="small"
              onClick={handleCopy}
              aria-label={copied ? 'Copied' : 'Copy message'}
              sx={{
                p: 0.25,
                color: copied ? 'success.main' : 'text.disabled',
                '&:hover': { color: copied ? 'success.main' : 'text.secondary', bgcolor: 'transparent' },
               }}
             >
               {copied ? <CheckIcon style={{ fontSize: 14 }} /> : <ContentCopyIcon style={{ fontSize: 14 }} />}
             </IconButton>
           </Box>
         ) : null}
      </Box>
      {!isAssistant && <UserAvatar />}
     </Box>
   );
}
