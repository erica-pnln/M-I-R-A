"use client";

import { usePathname } from "next/navigation";
import Nav from "@/components/Nav";
import FloatingSearchButton from "@/components/FloatingSearchButton";

const AUTH_ROUTES = ["/login"];

export default function AppShell({ children }) {
  const pathname = usePathname();
  const isAuthRoute = AUTH_ROUTES.includes(pathname);

  return (
    <div id="app-root">
      {!isAuthRoute && <Nav />}
      <main
        className={`mira-main mx-auto w-full max-w-[1800px] px-4 py-5 sm:px-6 lg:px-8${isAuthRoute ? " mira-main-auth" : ""}`}
      >
        {!isAuthRoute && <FloatingSearchButton />}
        {children}
      </main>
    </div>
  );
}
