export default function TenantSwitcher({ tenant, onChange }: { tenant: string; onChange: (value: string) => void }) {
  return (
    <div className="tenant-switcher">
      <label htmlFor="demo-workspace">Demo workspace</label>
      <select id="demo-workspace" aria-describedby="workspace-help" value={tenant} onChange={(event) => onChange(event.target.value)}>
        <option value="demo-alpha">Alpha</option>
        <option value="demo-beta">Beta</option>
      </select>
      <span id="workspace-help" className="sr-only">Saved findings are separate in Alpha and Beta. These demo workspaces are not authenticated user accounts.</span>
    </div>
  );
}
