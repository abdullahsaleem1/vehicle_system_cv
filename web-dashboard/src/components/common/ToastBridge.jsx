import { App } from 'antd';
import { bindToasts } from '../../utils/toast';

const ToastBridge = () => {
  const { message, notification } = App.useApp();
  bindToasts({ message, notification });
  return null;
};
export default ToastBridge;
