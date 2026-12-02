import { createBrowserRouter } from "react-router-dom";
import HomePage from "../pages/HomePageLive";
import CalendarPage from "../pages/CalendarPageLive";
import PassportRedirectPage from "../pages/PassportRedirectPage";
import PassportPage from "../pages/PassportPetPage";
import PassportEditPage from "../pages/PassportPetEditPage";
import ProfilePage from "../pages/ProfilePageLive";
import ProcedurePage from "../pages/ProcedurePetPage";
import SubscriptionsPage from "../pages/SubscriptionsPage";
import HealthCheckPage from "../pages/HealthCheckPage";
import PetTransferPage from "../pages/PetTransferPage";
import AccountCopyPage from "../pages/AccountCopyPage";
import AdminTariffsPage from "../pages/AdminTariffsPage";
import OnboardingPage from "../pages/OnboardingPage";

export const router = createBrowserRouter([
  { path: "/", element: <HomePage /> },
  { path: "/onboarding", element: <OnboardingPage /> },
  { path: "/calendar", element: <CalendarPage /> },
  { path: "/pet-friendly", lazy: async () => ({ Component: (await import("../pages/PetFriendlyMapPage")).default }) },
  { path: "/subscriptions", element: <SubscriptionsPage /> },
  { path: "/passport", element: <PassportRedirectPage /> },
  { path: "/passport/edit", element: <PassportEditPage /> },
  { path: "/passport/:petId", element: <PassportPage /> },
  { path: "/passport/:petId/edit", element: <PassportEditPage /> },
  { path: "/profile", element: <ProfilePage /> },
  { path: "/procedure/:type/:petId", element: <ProcedurePage /> },
  { path: "/health-check/:petId", element: <HealthCheckPage /> },
  { path: "/transfer/:token", element: <PetTransferPage /> },
  { path: "/account-copy", element: <AccountCopyPage /> },
  { path: "/account-copy/:token", element: <AccountCopyPage /> },
  { path: "/admin/tariffs", element: <AdminTariffsPage /> },
]);
