// The pages and their addresses (Hungarian, for the users). Every page but the login needs a
// session; a temporary password leads to the password change first. The server checks all of this
// again on every request — the pages only decide what to show.
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router";

import { useAuth } from "./auth";
import { CustomerRoute } from "./pages/CustomerPage";
import { HomePage } from "./pages/HomePage";
import { InvoicePage } from "./pages/InvoicePage";
import { ItemPage } from "./pages/ItemPage";
import { Layout } from "./pages/Layout";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { PasswordPage } from "./pages/PasswordPage";
import { T } from "./strings";

function RequireUser({ allowTemporary = false }: { allowTemporary?: boolean }) {
  const { status, user } = useAuth();
  const location = useLocation();
  if (status === "checking") return <p className="quiet gate-wait">{T.loading}</p>;
  if (!user) return <Navigate to="/belepes" replace state={{ from: location.pathname + location.search }} />;
  if (user.must_change_password && !allowTemporary) {
    return <Navigate to="/jelszo" replace state={{ from: location.pathname + location.search }} />;
  }
  return <Outlet />;
}

export function App() {
  return (
    <Routes>
      <Route path="/belepes" element={<LoginPage />} />
      <Route element={<RequireUser allowTemporary />}>
        <Route path="/jelszo" element={<PasswordPage />} />
      </Route>
      <Route element={<RequireUser />}>
        <Route element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="/vevo/:code" element={<CustomerRoute />} />
          <Route path="/szamla" element={<InvoicePage />} />
          <Route path="/cikk" element={<ItemPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
    </Routes>
  );
}
