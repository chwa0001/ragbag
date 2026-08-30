import { Box, Paper, Typography, Divider, CircularProgress } from '@mui/material';
import type { Message } from '../types';
import SmartToyIcon from '@mui/icons-material/SmartToy';
import FaceIcon from '@mui/icons-material/Face';

const avatarStyle = {
  width: 32,
  height: 32,
  borderRadius: '50%',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  flexShrink: 0,
} as const;

const robotAvatarBg = { ...avatarStyle, bgcolor: '#2a2f3a' };
const userAvatarBg = { ...avatarStyle, bgcolor: '#2a2f3a' };

function RobotAvatar() {
  return (
    <div style={robotAvatarBg}>
      <SmartToyIcon/>
    </div>
  );
}

function UserAvatar() {
  return (
    <div style={userAvatarBg}>
      <FaceIcon/>
    </div>
  );
}

export default function MessageBubble({ message }: { message: Message }) {
  const isAssistant = message.role === 'assistant';
  const hasSources = !!message.sources && message.sources.length > 0;

  return (
    <Box
      sx={{
        display: 'flex',
        justifyContent: isAssistant ? 'flex-start' : 'flex-end',
        mb: 2,
      }}
    >
      {isAssistant && <RobotAvatar />}
      <Box sx={{ display: 'flex', alignItems: 'flex-start', maxWidth: '80%' }}>
        <Paper
           elevation={0}
           sx={{
             p: 2,
             borderRadius: 2,
             bgcolor: isAssistant ? '#2a2f3a' : '#1976d2',
             color: isAssistant ? 'text.primary' : '#fff',
            }}
          >
            {isAssistant && message.content === '' ? (
              <CircularProgress size={20} />
            ) : (
              <Typography variant="body1" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                {message.content}
              </Typography>
            )}
          {hasSources && (
            <>
              <Divider sx={{ my: 1, opacity: isAssistant ? 0.1 : 0.2 }} />
              {message.sources!.map((src, j) => (
                  <Typography
                   key={j}
                   variant="caption"
                   sx={{ display: 'block', opacity: 0.7, wordBreak: 'break-word' }}
                  >
                    — {src.source}{src.page != null ? ` (p.${src.page})` : ''} (score: {src.score.toFixed(2)})
                  </Typography>
              ))}
            </>
          )}
        </Paper>
        {!isAssistant && <UserAvatar />}
      </Box>
      {isAssistant && <RobotAvatar />}
    </Box>
  );
}
