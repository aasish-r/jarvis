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
      <div className="flex flex-1">
        <main className="flex-1 flex justify-center">
          <div className="w-full max-w-[640px] px-12 py-10 lg:px-18">
            <Outlet />
          </div>
        </main>
        <CompanionRail />
      </div>
    </div>
  );
}
