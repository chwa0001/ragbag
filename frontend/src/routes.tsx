import { Routes as Router, Route, Navigate } from 'react-router-dom';
import Chat from './components/home';

const Routes = () => {
  return (
    <Router>
      <Route path="/" element={<Chat />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Router>
  );
};

export default Routes;
