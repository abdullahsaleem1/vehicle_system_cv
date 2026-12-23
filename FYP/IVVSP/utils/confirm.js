import { Alert, Platform } from 'react-native';

/** Ask before a step that cannot be undone. `Alert.alert` does nothing on the web, so the browser's own box is used there. */
export function confirmAction({ title, message, action, onConfirm }) {
  if (Platform.OS === 'web') {
    if (globalThis.confirm?.(`${title}\n\n${message}`)) onConfirm();
    return;
  }
  Alert.alert(title, message, [
    { text: 'Go back', style: 'cancel' },
    { text: action, style: 'destructive', onPress: onConfirm },
  ]);
}
