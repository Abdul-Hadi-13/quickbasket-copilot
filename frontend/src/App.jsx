import React from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Footer, TopHeader } from "./components/Chrome.jsx";
import CustomerPortal from "./pages/CustomerPortal.jsx";
import StaffPortal from "./pages/StaffPortal.jsx";

export default function App() {
  return (
    <div className="app-root">
      <TopHeader />
      <Routes>
        <Route path="/" element={<CustomerPortal />} />
        <Route path="/staff" element={<StaffPortal />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <Footer />
    </div>
  );
}
