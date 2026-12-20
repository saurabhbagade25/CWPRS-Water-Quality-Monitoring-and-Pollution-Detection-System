import { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Menu,
  X,
  LayoutDashboard,
  MapPin,
  Brain,
  Camera,
  History,
  FileText,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";

function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const { isAdmin } = useAuth();

  const mainItems = [
    {
      name: "Dashboard",
      path: "/dashboard",
      icon: LayoutDashboard,
    },
    {
      name: "Map",
      path: "/map",
      icon: MapPin,
    },
    {
      name: "ML Analysis",
      path: "/ml",
      icon: Brain,
    },
    {
      name: "Camera",
      path: "/camera",
      icon: Camera,
    },
    {
      name: "History",
      path: "/history",
      icon: History,
    },
  ];

  const systemItems = [
    {
      name: "Reports",
      path: "/reports",
      icon: FileText,
    },
    {
      name: "Settings",
      path: "/settings",
      icon: Settings,
    },
    ...(isAdmin ? [{ name: "Admin", path: "/admin", icon: ShieldCheck }] : []),
  ];

  const renderItems = (items) => {
    return items.map((item) => {
      const Icon = item.icon;

      return (
        <NavLink
          key={item.path}
          to={item.path}
          className="nav-item"
          title={collapsed ? item.name : ""}
        >
          <Icon size={20} />
          {!collapsed && <span>{item.name}</span>}
        </NavLink>
      );
    });
  };

  return (
    <aside className={`sidebar ${collapsed ? "collapsed" : ""}`}>
      <div className="sidebar-header">
        {!collapsed && (
          <div className="brand">
            <div className="brand-logo">💧</div>
            <div>
              <h2>CWPRS</h2>
              <p>Water Quality System</p>
            </div>
          </div>
        )}

        <button
          className="menu-button"
          onClick={() => setCollapsed(!collapsed)}
        >
          {collapsed ? <Menu size={24} /> : <X size={24} />}
        </button>
      </div>

      <nav className="sidebar-nav">
        {!collapsed && <p className="nav-section-title">MAIN</p>}
        {renderItems(mainItems)}

        {!collapsed && <p className="nav-section-title">SYSTEM</p>}
        {renderItems(systemItems)}

      </nav>
    </aside>
  );
}

export default Sidebar;
