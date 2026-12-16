import { ConfigProvider, App as AntApp } from 'antd';
import AppRouter from './routes/AppRouter';
import ToastBridge from './components/common/ToastBridge';
import { antdTheme } from './theme';

function App() {
  return (
    <ConfigProvider theme={antdTheme}>
      <AntApp>
        <ToastBridge />
        <AppRouter />
      </AntApp>
    </ConfigProvider>
  );
}

export default App;
