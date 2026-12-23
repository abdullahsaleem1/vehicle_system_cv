import { Alert, Platform } from 'react-native';
import { t } from '../i18n';

/** Ask before a step that cannot be undone. `Alert.alert` does nothing on the web, so the browser's own box is used there. */
export function confirmAction({ title, message, action, onConfirm }) {
  if (Platform.OS === 'web') {
    if (globalThis.confirm?.(`${t(title)}\n\n${t(message)}`)) onConfirm();
    return;
  }
  Alert.alert(t(title), t(message), [
    { text: t('Go back'), style: 'cancel' },
    { text: t(action), style: 'destructive', onPress: onConfirm },
  ]);
}
