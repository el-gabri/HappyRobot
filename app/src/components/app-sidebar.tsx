"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";

import { withEnvs } from "@/lib/desk/envs";
import {
  IconCalendarWeek,
  IconInbox,
  IconLayoutDashboard,
  IconPhoneCall,
  IconRoute,
  IconSettings,
  IconTruck,
} from "@tabler/icons-react";

const PAGES = [
  { href: "/", label: "Overview", icon: IconLayoutDashboard },
  { href: "/brief", label: "Monday brief", icon: IconCalendarWeek },
  { href: "/calls", label: "Calls", icon: IconPhoneCall },
  { href: "/queue", label: "Senior Rep Queue", icon: IconInbox },
  { href: "/carriers", label: "Carriers", icon: IconTruck },
  { href: "/lanes", label: "Lanes", icon: IconRoute },
  { href: "/settings", label: "Settings", icon: IconSettings },
];

import logo from "@/brand-assets/blacklogo.png";
import icon from "@/brand-assets/blackicon.png";
import {
  Sidebar,
  SidebarContent,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from "@/components/ui/sidebar";

export function AppSidebar() {
  const pathname = usePathname();
  const search = useSearchParams().toString();
  const { state } = useSidebar();
  const collapsed = state === "collapsed";

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="h-16 justify-center">
        <Link
          href="/"
          className="flex h-10 w-full items-center justify-start pl-2.5 pr-3 group-data-[collapsible=icon]:size-8! group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:p-1!"
        >
          {collapsed ? (
            <img
              src={icon.src}
              alt="HappyRobot"
              className="size-7 shrink-0 object-contain"
            />
          ) : (
            <img
              src={logo.src}
              alt="HappyRobot"
              className="h-5 w-auto max-w-full object-contain object-left"
            />
          )}
        </Link>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup className="pt-6">
          <SidebarGroupContent>
            <SidebarMenu>
              {PAGES.map((page) => {
                const active = page.href === "/" ? pathname === "/" : pathname.startsWith(page.href);
                return (
                  <SidebarMenuItem key={page.href}>
                    <SidebarMenuButton isActive={active} tooltip={page.label} render={<Link href={withEnvs(page.href, search)} />}>
                      <page.icon />
                      <span>{page.label}</span>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                );
              })}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
    </Sidebar>
  );
}
