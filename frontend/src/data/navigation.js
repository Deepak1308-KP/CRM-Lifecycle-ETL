import {
  Activity,
  BarChart3,
  GitBranch,
  LayoutDashboard,
  ListChecks,
  Settings,
  ShieldAlert,
  UsersRound,
  UserRoundCog,
} from 'lucide-react'

export const navigationItems = [
  { label: 'Overview', path: '/', icon: LayoutDashboard, description: 'A live view of your customer lifecycle operations.' },
  { label: 'Leads', path: '/leads', icon: UsersRound, description: 'Review lead records, qualification signals, and contact details.' },
  { label: 'Lifecycle', path: '/lifecycle', icon: GitBranch, description: 'Explore lifecycle stages, movements, and routing decisions.' },
  { label: 'Team Queues', path: '/queues', icon: ListChecks, description: 'Monitor actionable work assigned across teams.' },
  { label: 'ETL Runs', path: '/etl-runs', icon: Activity, description: 'Inspect pipeline runs, snapshots, and processing history.' },
  { label: 'Data Quality', path: '/data-quality', icon: ShieldAlert, description: 'Review field rejects, quarantined records, and source health.' },
  { label: 'Analytics', path: '/analytics', icon: BarChart3, description: 'Understand pipeline outcomes and customer lifecycle performance.' },
  { label: 'User Management', path: '/users', icon: UserRoundCog, description: 'Manage team members and workspace access.' },
  { label: 'Settings', path: '/settings', icon: Settings, description: 'Configure workspace preferences and lifecycle rules.' },
]
