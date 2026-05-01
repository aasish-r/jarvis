import { Outlet } from "react-router-dom";
import { BellDropdown } from "./BellDropdown";
import { CompanionRail } from "./CompanionRail";
import { TopNav } from "./TopNav";

interface Props {
  userName: string;
  onLogout: () => void;
}

export function AppShell({ userName, onLogout }: Props) {
  return (
    <div className="min-h-screen bg-bg-page flex flex-col">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={<BellDropdown />}
      />
      <div className="flex flex-col md:flex-row flex-1">
        <main className="flex-1 flex justify-center">
          <div className="w-full max-w-[640px] px-6 py-8 md:px-12 md:py-10">
            <Outlet />
          </div>
        </main>
        <CompanionRail />
      </div>
    </div>
  );
}
