"use client"

import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import { Sidebar } from "./sidebar"
import { Topbar } from "./topbar"
import { BlockedScreen } from "./blocked-screen"
import {
  BUSINESS_BLOCKED_EVENT,
  getStoredCurrentBusiness,
  getStoredToken,
  isPlatformAdmin,
  type BusinessBlockedDetail,
} from "@/lib/api"

interface DashboardLayoutProps {
  children: React.ReactNode
}

export function DashboardLayout({ children }: DashboardLayoutProps) {
  const router = useRouter()
  const [isReady, setIsReady] = useState(false)
  const [blocked, setBlocked] = useState<BusinessBlockedDetail | null>(null)

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login")
      return
    }

    const admin = isPlatformAdmin()
    const business = getStoredCurrentBusiness()
    // Platform admins without a business of their own belong in /admin, not in a business dashboard.
    if (admin && !business) {
      router.replace("/admin")
      return
    }
    if (!admin && business?.is_blocked) {
      setBlocked({ message: business.blocked_message ?? null, contact: business.blocked_contact ?? null })
    }

    function handleBlocked(event: Event) {
      if (!admin) setBlocked((event as CustomEvent<BusinessBlockedDetail>).detail)
    }

    window.addEventListener(BUSINESS_BLOCKED_EVENT, handleBlocked)
    setIsReady(true)
    return () => window.removeEventListener(BUSINESS_BLOCKED_EVENT, handleBlocked)
  }, [router])

  if (!isReady) {
    return null
  }

  if (blocked) {
    return <BlockedScreen message={blocked.message} contact={blocked.contact} />
  }

  return (
    <div className="min-h-screen bg-background">
      <Sidebar />
      <div className="min-w-0 lg:pl-64">
        <Topbar />
        <main className="mx-auto min-w-0 max-w-[1600px] p-3 sm:p-5 lg:p-7">{children}</main>
      </div>
    </div>
  )
}
