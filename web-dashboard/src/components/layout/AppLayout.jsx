import { useEffect } from 'react';
import { Layout, Alert, Button } from 'antd';
import { useLocation } from 'react-router-dom';
import { notification } from '../../utils/toast';
import AppSidebar from './AppSidebar';
import AppHeader from './AppHeader';
import AccidentAlarm from '../common/AccidentAlarm';
import SosBar from '../common/SosBar';
import HelpTips from '../common/HelpTips';
import { getMenu, matchMenu } from './menuConfig';
import useAuthStore from '../../store/authStore';
import useDataStore from '../../store/dataStore';
import { startRealtime, stopRealtime } from '../../services/realtime';
import { loadAllData } from '../../services/dataService';
import { useSignOut } from '../../services/authService';
import { USE_MOCK_DATA } from '../../config';

const { Content } = Layout;

const AppLayout = ({ children }) => {
  const signOut = useSignOut();
  const sync = useDataStore((s) => s.sync);
  const user = useAuthStore((s) => s.user);
  const page = matchMenu(getMenu(user), useLocation().pathname)?.module;

  // live data feed runs for as long as someone is signed in; with a real backend the collections are loaded first
  useEffect(() => {
    if (!USE_MOCK_DATA) loadAllData();
    startRealtime();
    return () => stopRealtime();
  }, []);

  // NFR-08: warn 5 minutes before the session ends, sign out at expiry
  useEffect(() => {
    let warned = false;
    const check = () => {
      const { expiresAt } = useAuthStore.getState();
      if (!expiresAt) return;
      const left = expiresAt - Date.now();
      if (left <= 0) {
        notification.warning({ message: 'Session expired', description: 'Your session has ended. Please sign in again.' });
        signOut({ silent: true });
      } else if (left < 5 * 60000 && !warned) {
        warned = true;
        notification.info({ message: 'Session ending soon', description: 'You will be signed out in under 5 minutes.' });
      }
    };
    check();
    const t = setInterval(check, 15000);
    return () => clearInterval(t);
  }, [signOut]);

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <HelpTips page={page} />
      {!USE_MOCK_DATA && <AccidentAlarm />}
      <AppSidebar />
      <Layout style={{ minWidth: 0 }}>
        <AppHeader />
        <Content className="app-content">
          {!USE_MOCK_DATA && <SosBar />}
          {sync?.status === 'error' && (
            <Alert type="error" showIcon style={{ marginBottom: 16 }} title="Could not load data from the server"
              description={sync.error} action={<Button size="small" onClick={() => loadAllData()}>Retry</Button>} />
          )}
          {children}
        </Content>
      </Layout>
    </Layout>
  );
};

export default AppLayout;
