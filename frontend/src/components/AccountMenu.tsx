// The logged-in user's name and role in the top bar; a click opens the account menu (password
// change, logout), so neither sits next to the search box to be hit by mistake. Closes on a click
// outside, on Esc, and when the page changes.
import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation } from "react-router";

import { useAuth } from "../auth";
import { T } from "../strings";

export function AccountMenu() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const menuId = useId();
  const box = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => { setOpen(false); }, [location.pathname, location.search]);

  useEffect(() => {
    if (!open) return;
    function away(event: PointerEvent) {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  return (
    <div className="account" ref={box}>
      <button type="button" className="account-button" aria-expanded={open} aria-controls={menuId}
              aria-label={T.bar.accountMenu} onClick={() => setOpen((o) => !o)}>
        <span className="account-name">{user?.display_name}</span>
        <span className="bar-role">{user ? T.role[user.role] ?? user.role : ""}</span>
      </button>
      {open && (
        <ul id={menuId} className="account-menu">
          <li>
            <Link to="/jelszo" state={{ from: location.pathname + location.search }}>{T.bar.changePassword}</Link>
          </li>
          <li>
            <button type="button" onClick={() => { void logout(); }}>{T.bar.logout}</button>
          </li>
        </ul>
      )}
    </div>
  );
}
