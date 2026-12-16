// antd v6: static message/notification cannot read the theme. ToastBridge (mounted inside <App>) hands us the themed instances.
let api = { message: null, notification: null };
export const bindToasts = (a) => { api = a; };
const proxy = (kind) => new Proxy({}, { get: (_, method) => (...args) => {
  const target = api[kind];
  return target ? target[method](...args) : undefined;
} });
export const message = proxy('message');
export const notification = proxy('notification');
