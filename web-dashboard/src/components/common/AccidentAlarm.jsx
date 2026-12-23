import { useEffect, useState } from 'react';
import { Button, Modal } from 'antd';
import { SoundOutlined, WarningFilled } from '@ant-design/icons';
import { useScoped, useNow, useRoleNav } from '../../hooks/useData';
import { mediaUrl } from '../../services/backend';
import { can } from '../../utils/access';
import { timeAgo } from '../../utils/format';

const RECENT_MS = 30 * 60000;                       // after a reload, older alarms stay in the list without a sound
const SEEN_KEY = 'ivvsp-accidents-seen';
const loadSeen = () => { try { return JSON.parse(sessionStorage.getItem(SEEN_KEY)) || []; } catch { return []; } };

// Two tones, like a siren. Browsers allow it once the user has clicked something on the page.
const siren = (audio) => {
  [880, 660].forEach((hz, i) => {
    const at = audio.currentTime + i * 0.35;
    const tone = audio.createOscillator();
    const volume = audio.createGain();
    tone.frequency.value = hz;
    volume.gain.setValueAtTime(0.0001, at);
    volume.gain.exponentialRampToValueAtTime(0.25, at + 0.03);
    volume.gain.exponentialRampToValueAtTime(0.0001, at + 0.33);
    tone.connect(volume).connect(audio.destination);
    tone.start(at);
    tone.stop(at + 0.35);
  });
};

// A possible accident interrupts whatever page is open, with a sound, until somebody looks at it.
const AccidentAlarm = () => {
  const { alerts, user } = useScoped();
  const go = useRoleNav();
  const now = useNow(5000);
  const [seen, setSeen] = useState(loadSeen);
  const [mutedId, setMutedId] = useState(null);
  const waiting = can(user, 'alerts.view')
    ? alerts.filter((a) => a.type === 'accident' && ['New', 'Escalated'].includes(a.status) && now - a.ts < RECENT_MS && !seen.includes(a.id)).sort((a, b) => a.ts - b.ts)
    : [];
  const alarm = waiting[0];
  const sounding = !!alarm && mutedId !== alarm.id;

  useEffect(() => {
    if (!sounding) return undefined;
    const audio = new AudioContext();
    siren(audio);
    const t = setInterval(() => siren(audio), 2000);
    return () => { clearInterval(t); audio.close(); };
  }, [sounding]);

  const close = () => {
    const next = [...seen, alarm.id].slice(-50);
    sessionStorage.setItem(SEEN_KEY, JSON.stringify(next));
    setSeen(next);
  };

  return (
    <Modal open={!!alarm} onCancel={close} mask={{ closable: false }} width={560} className="accident-alarm"
      title={<span className="accident-title"><WarningFilled /> Possible accident</span>}
      footer={alarm && [
        <Button key="mute" icon={<SoundOutlined />} disabled={!sounding} onClick={() => setMutedId(alarm.id)}>Stop the sound</Button>,
        <Button key="open" type="primary" danger onClick={() => { close(); go(`road-safety?accident=${alarm.id}`); }}>Open and respond</Button>,
      ]}>
      {alarm && (
        <div role="alert">
          {alarm.snapshot && <img src={mediaUrl(alarm.snapshot)} alt="Picture from the camera at the time of the accident" className="accident-picture" />}
          <div style={{ fontSize: 16, fontWeight: 600 }}>{alarm.details.camera}</div>
          <div className="card-sub">{timeAgo(alarm.ts)}. {waiting.length > 1 ? `${waiting.length - 1} more waiting. ` : ''}Check the pictures: the camera can be wrong.</div>
        </div>
      )}
    </Modal>
  );
};
export default AccidentAlarm;
