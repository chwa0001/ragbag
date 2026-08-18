import { createTheme } from "@mui/material/styles";

export const theme = createTheme({
  palette: {
    mode: 'dark',
    primary: {
      main: '#42a5f5',
    },
    secondary: {
      light: '#0066ff',
      main: '#ce93d8',
      contrastText: '#ffcc00',
    },
    background: {
      default: '#12151c',
      paper: '#1c2029',
    },
    text: {
      primary: '#f5f5f5',
      secondary: '#b0b6c0',
    },
    divider: 'rgba(255,255,255,0.12)',
    contrastThreshold: 3,
    tonalOffset: 0.2,
  }
});
