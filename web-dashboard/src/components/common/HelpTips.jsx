import { useEffect, useState } from 'react';
import { Tooltip } from 'antd';
import { controlAt, tipFor } from '../../data/tips';

const WAIT_MS = 450;

// Shows the help of the control under the mouse or with the keyboard focus. Mounted once, so pages need no tooltip code.
const HelpTips = ({ page }) => {
  const [tip, setTip] = useState(null); // { text, box }

  useEffect(() => {
    let timer;
    let current = null;
    const hide = () => { clearTimeout(timer); current?.removeAttribute('aria-description'); current = null; setTip(null); };
    const show = (target, wait) => {
      const control = controlAt(target);
      if (control?.el === current && current) return;
      hide();
      const text = control && tipFor(page, control.name);
      if (!text) return;
      current = control.el;
      current.setAttribute('aria-description', text); // screen readers say it with the control
      timer = setTimeout(() => {
        if (!current?.isConnected) return;
        const { left, top, width, height } = current.getBoundingClientRect();
        setTip({ text, box: { left, top, width, height } });
      }, wait);
    };
    const over = (e) => { if (e.pointerType === 'mouse') show(e.target, WAIT_MS); };
    const focus = (e) => { if (e.target.matches?.(':focus-visible')) show(e.target, 0); };
    const key = (e) => { if (e.key === 'Escape') hide(); };
    const events = [['pointerover', over], ['focusin', focus], ['focusout', hide], ['pointerdown', hide], ['scroll', hide], ['keydown', key]];
    events.forEach(([name, run]) => document.addEventListener(name, run, true));
    return () => { hide(); events.forEach(([name, run]) => document.removeEventListener(name, run, true)); };
  }, [page]);

  return tip && (
    <Tooltip open title={tip.text} zIndex={2000} mouseEnterDelay={0} styles={{ root: { pointerEvents: 'none' } }}>
      <span style={{ position: 'fixed', pointerEvents: 'none', ...tip.box }} />
    </Tooltip>
  );
};

export default HelpTips;
