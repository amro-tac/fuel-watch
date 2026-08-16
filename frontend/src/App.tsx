import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import DashboardPage from "./pages/DashboardPage";
import DevicePage from "./pages/DevicePage";
import FillsPage from "./pages/FillsPage";
import FlagsPage from "./pages/FlagsPage";
import FleetPage from "./pages/FleetPage";
import LoginPage from "./pages/LoginPage";
import PumpPage from "./pages/PumpPage";
import ScorecardPage from "./pages/ScorecardPage";
import TankPage from "./pages/TankPage";
import TripsPage from "./pages/TripsPage";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      {/* Outside the Layout: the pump screen is a different job for a
          different person, and the admin chrome would only be in the way
          of someone standing at a nozzle. */}
      <Route
        path="/pump"
        element={
          <ProtectedRoute>
            <PumpPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/"
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="flags" element={<FlagsPage />} />
        <Route path="fills" element={<FillsPage />} />
        <Route path="trips" element={<TripsPage />} />
        <Route path="tank" element={<TankPage />} />
        <Route path="device" element={<DevicePage />} />
        <Route path="fleet" element={<FleetPage />} />
        <Route path="drivers/:driverId" element={<ScorecardPage />} />
      </Route>
    </Routes>
  );
}
