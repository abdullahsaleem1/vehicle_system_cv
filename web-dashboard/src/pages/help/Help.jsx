import { Card, PageTop } from '../../components/ui/Card';
import Guide from '../../components/common/Guide';

const Help = () => (
  <div>
    <PageTop title="Help & Guide" sub="Short how-tos for the pages you can use. The ? button at the top opens the same guide on any page." />
    <Card><Guide /></Card>
  </div>
);

export default Help;
