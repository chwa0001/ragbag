import { Box, Paper, Typography, Divider } from '@mui/material';
import type { Message } from '../types';

const avatarStyle = {
  width: 32,
  height: 32,
  borderRadius: '50%',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  flexShrink: 0,
} as const;

const robotAvatarBg = { ...avatarStyle, bgcolor: '#e3f2fd' };
const userAvatarBg = { ...avatarStyle, bgcolor: '#e8eaf6' };
const iconSize = 18;

function RobotAvatar() {
  return (
    <div style={robotAvatarBg}>
      <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="#1976d2">
        <path d="M12 2a2 2 0 0 1 2 2c0 .74-.4 1.39-1 1.73V7h3a4 4 0 0 1 4 4v2a2 2 0 0 1-2 2h-1v2h2a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2h2v-2H8a2 2 0 0 1-2-2v-2a4 4 0 0 1 4-4h3V5.73A2 2 0 0 1 12 2zm-4 10a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm8 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2z" />
      </svg>
    </div>
  );
}

function UserAvatar() {
  return (
    <div style={userAvatarBg}>
      <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="#3949ab">
        <path d="M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z" />
      </svg>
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
            bgcolor: isAssistant ? '#fff' : '#1976d2',
            color: isAssistant ? 'text.primary' : '#fff',
          }}
        >
          <Typography variant="body1" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
            {message.content}
          </Typography>
          {hasSources && (
            <>
              <Divider sx={{ my: 1, opacity: isAssistant ? 0.1 : 0.2 }} />
              {message.sources!.map((src, j) => (
                <Typography
                  key={j}
                  variant="caption"
                  sx={{ display: 'block', opacity: 0.7, wordBreak: 'break-word' }}
                >
                  — {src.source} (score: {src.score.toFixed(2)})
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
