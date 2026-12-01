import { useUser } from '../../auth/AuthContext';
import { Card, PageHeader } from '../../components/ui';

export function AgentHomePage() {
  const user = useUser();
  return (
    <div>
      <PageHeader title={`Welcome, ${user.full_name}`} />
      <Card title="Agent workspace: coming soon">
        <p className="text-sm text-fg-muted">
          The agent area (assigned customers, quotes and applications on their behalf) is planned for a later milestone.
        </p>
      </Card>
    </div>
  );
}
