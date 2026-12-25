import {
  LayoutDashboard,
  Users,
  UserRoundPlus,
  Building2,
  SlidersHorizontal,
  Inbox,
  Workflow,
  ShieldAlert,
  FileUp,
  ListChecks,
  ChartNoAxesCombined,
  Wallet,
  FileCheck2,
  ClipboardCheck,
  ScanSearch,
} from 'lucide-react'
import type { AppRole } from './auth/roleAdapter'

const apiMode = import.meta.env.VITE_DATA_MODE === 'api'
export const importContractPreview = apiMode && import.meta.env.MODE === 'contract-preview'

// Live only: the demonstration shows validation as a tab inside Batch Processing.
const validation = apiMode
  ? [{ slug: 'validation', name: 'Validation Findings', icon: ClipboardCheck }]
  : []
const dashboard = { slug: 'dashboard', name: 'Dashboard', icon: LayoutDashboard }
export const navigation = {
  Admin: [
    dashboard,
    { slug: 'users', name: 'Users', icon: Users },
    { slug: 'create-account', name: 'Create Account', icon: UserRoundPlus },
    // The live deployment has one configured business. Assignments belong to the prototype only.
    ...(apiMode ? [] : [{ slug: 'assignments', name: 'Business Assignments', icon: Building2 }]),
    { slug: 'configuration', name: 'System Configuration', icon: SlidersHorizontal },
    ...(apiMode ? [{ slug: 'submissions', name: 'Submissions', icon: Inbox }] : []),
    ...validation,
  ],
  Manager: [
    dashboard,
    { slug: 'submissions', name: 'Submissions', icon: Inbox },
    { slug: 'batch', name: 'Batch Processing', icon: Workflow },
    ...validation,
    { slug: 'quarantine', name: 'Quarantine Review', icon: ShieldAlert },
  ],
  Seller: [
    dashboard,
    { slug: 'submit', name: 'Submit Data', icon: FileUp },
    { slug: 'status', name: 'Submission Status', icon: ListChecks },
    { slug: 'forecasts', name: 'Forecasts', icon: ChartNoAxesCombined },
    { slug: 'spending', name: 'Customer Spending', icon: Wallet },
    { slug: 'repairs', name: 'Repair Explanations', icon: FileCheck2 },
  ],
} satisfies Record<AppRole, { slug: string; name: string; icon: typeof LayoutDashboard }[]>
// The live import API exposes a subset of the interactive demonstration.
export function supportsImportPage(role: AppRole, slug: string) {
  if (slug === 'dashboard') return true
  if (role === 'Seller') return slug === 'submit' || slug === 'status'
  if (slug === 'validation') return true
  if (role === 'Manager') return slug === 'submissions' || slug === 'batch'
  return slug === 'submissions'
}

export const upcomingManagerViews = [{ name: 'Anomaly Detection', icon: ScanSearch }]

export const href = (role: AppRole, slug: string) => '#/' + role.toLowerCase() + '/' + slug
