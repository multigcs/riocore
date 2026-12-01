import copy
import glob
import importlib
import json
import os
import shutil
import sys
import traceback

from riocore.generator.documentation import documentation

from .generator.LinuxCNC import LinuxCNC

riocore_path = os.path.dirname(__file__)

loginfo = []


def log(text):
    # if text in loginfo:
    #    return
    print(text)
    loginfo.append(text)


def log_get(lines=100):
    return "\n".join(loginfo[:lines])


def log_clear():
    loginfo.clear()


gui_dict = {
    "axis": {
        "comment": "Tk based GUI (default)",
        "vcp": {"pyvcp": {"prefix": "pyvcp"}, "gladevcp": {"prefix": "gladevcp"}},
    },
    "next": {
        "comment": "fancy GUI for touchscreens",
        "vcp": {"pyvcp": {"prefix": "pyvcp"}},
    },
    "qtdragon": {
        "comment": "nice QT based GUI",
        "vcp": {"qtvcp": {"prefix": "qtdragon.rio-gui", "tablocation": ["tabWidget_utilities", "stackedWidget_mainTab", "tabWidget_setup"]}},
    },
    "qtdragon_hd": {
        "comment": "nice QT based GUI (HD-Version)",
        "vcp": {"qtvcp": {"prefix": "qtdragon.rio-gui", "tablocation": ["tabWidget_utilities", "stackedWidget_mainTab", "tabWidget_setup"]}},
    },
    "qtdragon_hd_vert": {
        "comment": "nice QT based GUI (HD-Version)",
        "vcp": {"qtvcp": {"prefix": "qtdragon.rio-gui", "tablocation": ["tabWidget_utilities", "stackedWidget_mainTab", "tabWidget_setup"]}},
    },
    "tklinuxcnc": {
        "comment": "TK based GUI",
    },
    "touchy": {
        "comment": "simple GUI for touchscreens",
    },
    "probe_basic": {
        "comment": "QT based GUI",
        "vcp": {"qtpyvcp": {"prefix": "qtpyvcp"}},
    },
    "probe_basic_lathe": {
        "comment": "QT based GUI for Lathe",
        "vcp": {"qtpyvcp": {"prefix": "qtpyvcp"}},
    },
    "gmoccapy": {
        "comment": "GTK based GUI",
        "vcp": {"gladevcp": {"prefix": "rio-gui", "tablocation": ["ntb_user_tabs"]}},
    },
    "gscreen": {
        "comment": "GTK based GUI",
        "vcp": {"gladevcp": {"prefix": "rio-gui", "tablocation": ["notebook_main"]}},
    },
    "tnc": {
        "comment": "QT based GUI by TurBoss",
        "vcp": {"qtpyvcp": {"prefix": "qtpyvcp"}},
    },
    "woodpecker": {
        "comment": "qtvcp based GUI",
    },
    "qtaxis": {
        "comment": "qtvcp based GUI",
        "cmd": "qtvcp -v qtaxis",
    },
    "gaxis": {
        "comment": "GTK based GUI",
        "cmd": "gscreen -c gaxis -c",
        "windowid": "gscreen",
    },
}
vcp_dict = {
    "auto": {"comment": "automatic selection by gui"},
    "pyvcp": {"comment": "Python Virtual Control Panel / Tk based"},
    "qtvcp": {"comment": "QT based"},
    "qtpyvcp": {"comment": "QT based"},
    "gladevcp": {"comment": "GTK-Based"},
}


class Plugins:
    def __init__(self, node_types=False):
        self.node_types = node_types
        self.plugin_modules = {}
        self.plugin_instances = []

    def list(self, splitted=False):
        plugins = []
        for plugin_path in sorted(glob.glob(os.path.join(riocore_path, "plugins", "*", "plugin.py"))):
            plugin_name = os.path.basename(os.path.dirname(plugin_path))
            self.load_plugins({"plugins": [{"type": plugin_name}]})
            plugin_instance = self.plugin_instances[-1]
            description = plugin_instance.DESCRIPTION
            info = plugin_instance.INFO
            keywords = plugin_instance.KEYWORDS
            if splitted is True:
                if "node_type" in plugin_instance.OPTIONS:
                    option_data = plugin_instance.OPTIONS["node_type"]
                    for option in option_data["options"]:
                        plugin_instance.plugin_setup["node_type"] = option
                        plugin_instance.setup()
                        description = copy.deepcopy(description)
                        info = copy.deepcopy(plugin_instance.INFO)
                        keywords = copy.deepcopy(plugin_instance.KEYWORDS) + option
                        plugins.append(
                            {
                                "name": f"{plugin_name} {option}",
                                "path": plugin_path,
                                "description": description,
                                "info": info,
                                "keywords": keywords,
                                "type": plugin_instance.TYPE,
                                "needs": plugin_instance.NEEDS,
                                "provides": plugin_instance.PROVIDES,
                            }
                        )
                else:
                    plugins.append(
                        {
                            "name": plugin_name,
                            "path": plugin_path,
                            "description": description,
                            "info": info,
                            "keywords": keywords,
                            "type": plugin_instance.TYPE,
                            "needs": plugin_instance.NEEDS,
                            "provides": plugin_instance.PROVIDES,
                        }
                    )
            else:
                plugins.append(
                    {
                        "name": plugin_name,
                        "path": plugin_path,
                        "description": description,
                        "info": plugin_instance.INFO,
                        "keywords": plugin_instance.KEYWORDS,
                        "type": plugin_instance.TYPE,
                        "needs": plugin_instance.NEEDS,
                        "provides": plugin_instance.PROVIDES,
                    }
                )
        return plugins

    def info(self, plugin_name):
        output = []
        self.load_plugins({"plugins": [{"type": plugin_name}]})
        plugin = self.plugin_instances[-1]
        plugin_path = os.path.join(riocore_path, "plugins", plugin_name)
        image_path = os.path.join(plugin_path, "image.png")
        tb_image_path = os.path.join(plugin_path, "testb.png")

        output.append(f"# {plugin.NAME}")

        if os.path.isfile(image_path):
            output.append("")
            output.append('<img align="right" width="320" src="image.png">')
            output.append("")

        if plugin.EXPERIMENTAL:
            output.append("")
            output.append("| :warning: EXPERIMENTAL |")
            output.append("|:-----------------------|")
            output.append("")

        if plugin.INFO:
            output.append(f"**{plugin.INFO}**")
            output.append("")
        if plugin.DESCRIPTION:
            output.append(plugin.DESCRIPTION.strip())
            output.append("")
        if plugin.KEYWORDS:
            output.append(f"* Keywords: {plugin.KEYWORDS}")
        if plugin.URL:
            output.append(f"* URL: {plugin.URL.strip()}")
        if plugin.NEEDS:
            output.append(f"* NEEDS: {', '.join(plugin.NEEDS)}")
        if plugin.PROVIDES:
            output.append(f"* PROVIDES: {', '.join(plugin.PROVIDES)}")
        output.append("")

        if "node_type" in plugin.OPTIONS:
            output.append("## Node-Types")
            output.append("| Name | Image |")
            output.append("| --- | --- |")
            for node_type in plugin.OPTIONS["node_type"]["options"]:
                image_path = os.path.join(plugin_path, "boards", f"{node_type}.png")
                img = "-"
                if os.path.isfile(image_path):
                    img = f'<img height="48" src="boards/{node_type}.png">'
                output.append(f"| {node_type} | {img} |")
            output.append("")

        output.append("## Pins:")
        output.append("*FPGA-pins*")
        output.append(plugin.show_pins())
        output.append("")
        output.append("## Options:")
        output.append("*user-options*")
        output.append(plugin.show_options())
        output.append("")
        output.append("## Signals:")
        output.append("*signals/pins in LinuxCNC*")
        output.append(plugin.show_signals())
        output.append("")
        output.append("## Interfaces:")
        output.append("*transport layer*")
        output.append(plugin.show_interfaces())
        output.append("")
        if plugin.VERILOGS:
            output.append("## Verilogs:")
            for vfile in plugin.VERILOGS:
                output.append(f" * [{vfile}]({vfile})")
            output.append("")

        if os.path.isfile(tb_image_path):
            output.append("## Testbench-Output:")
            output.append("")
            output.append('<img width="100%" src="testb.png">')
            output.append("")

        return "\n".join(output)

    def load_plugin(self, plugin_id, plugin_config, system_setup=None):
        try:
            plugin_type = plugin_config["type"]
            if plugin_type not in self.plugin_modules:
                if os.path.isfile(os.path.join(riocore_path, "plugins", plugin_type, "plugin.py")):
                    self.plugin_modules[plugin_type] = importlib.import_module(".plugin", f"riocore.plugins.{plugin_type}")
                elif not plugin_type or plugin_type[0] != "_":
                    ppath = os.path.join(riocore_path, "plugins", plugin_type, "plugin.py")
                    log(f"WARNING: plugin not found: {plugin_type}: {ppath}")

            if plugin_type in self.plugin_modules:
                plugin_instance = self.plugin_modules[plugin_type].Plugin(plugin_id, plugin_config, system_setup=system_setup)
                plugin_instance.setup_object = plugin_config
                for pin_name, pin_config in plugin_instance.pins().items():
                    if "pin" in pin_config and pin_config["pin"] and not pin_config["pin"].startswith("EXPANSION") and (pin_config["pin"] == "" or pin_config["pin"] is None):
                        log(f"WARNING: pin '{pin_name}' of '{plugin_instance.instances_name}' is not set / removed")
                        del pin_config["pin"]

                for option_name, option_data in plugin_instance.OPTIONS.items():
                    if option_name == "is_joint" and option_name not in plugin_instance.plugin_setup and option_data.get("default"):
                        plugin_instance.plugin_setup[option_name] = option_data.get("default")

                self.plugin_instances.append(plugin_instance)
                return plugin_instance
        except Exception:
            log(f"ERROR: loading plugin: {plugin_id} / {plugin_config}")
            log("##################################")
            traceback.print_exc(file=sys.stdout)
            log("##################################")
        return None

    def load_plugins(self, config, system_setup=None):
        if config["plugins"]:
            plugin_id = 0

            # sort plugins (fpga first)
            unsorted_plugins = list(config["plugins"])
            sorted_plugins = []
            for plugin_config in unsorted_plugins:
                if plugin_config["type"] != "fpga":
                    continue
                sorted_plugins.append(plugin_config)
            for plugin_config in unsorted_plugins:
                if plugin_config["type"] == "fpga":
                    continue
                sorted_plugins.append(plugin_config)

            for plugin_config in sorted_plugins:
                plugin_instance = self.load_plugin(plugin_id, plugin_config, system_setup=system_setup)
                if not plugin_instance:
                    log(f"plugin not found: {plugin_config.get('type') or plugin_config}")
                    return []
                plugin_id += 1

                # adding sub-plugins
                if hasattr(plugin_instance, "SUB_PLUGINS"):
                    for sub_plugin_config in plugin_instance.SUB_PLUGINS:
                        # update options
                        for key, value in plugin_config.get("sub", {}).get(sub_plugin_config["uid"], {}).items():
                            sub_plugin_config[key] = value
                        config["plugins"].append(sub_plugin_config)
                        sub_plugin_config["parent"] = plugin_instance
                        sub_plugin_instance = self.load_plugin(plugin_id, sub_plugin_config, system_setup=system_setup)
                        if not sub_plugin_instance:
                            log(f"sub_plugin not found: {sub_plugin_config.get('type') or sub_plugin_config}")
                            continue
                        for pin_name, pin_data in sub_plugin_instance.plugin_setup.get("pins", {}).items():
                            if "pin" in pin_data:
                                pin_data["pin"] = f"{plugin_config['uid']}:{pin_data['pin']}"
                        plugin_id += 1

            return self.plugin_instances
        return []


class Project:
    def __init__(self, configuration, output_path=None):
        plugins = Plugins()
        self.pin_mapping = {}
        self.timestamp = 0
        self.timestamp_last = 0
        self.duration = 0
        self.load_config(configuration, output_path)

        if self.config.get("jdata", {}).get("boardcfg"):
            print("ERROR: old config found, please open in rio-flow to convert and review:")
            print(f"    bin/rio-flow {configuration}")
            sys.exit(1)

        self.plugin_instances = plugins.load_plugins(self.config, system_setup=self.config)

        def bus_trace(target_pin, tracelist):
            tracelist.append(target_pin)
            busid = None
            for plugin_instance in self.plugin_instances:
                for pin_name, pin_data in plugin_instance.PINDEFAULTS.items():
                    if target_pin == f"{plugin_instance.instances_name}:{pin_name}" and (source := pin_data.get("source")):
                        busid = bus_trace(plugin_instance.plugin_setup.get("pins", {}).get(source, {}).get("pin"), tracelist) or pin_data.get("busid") or busid
            return busid

        for plugin_instance in self.plugin_instances:
            for pin_name, pin_data in plugin_instance.plugin_setup.get("pins", {}).items():
                if plugin_instance.PINDEFAULTS.get(pin_name, {}).get("bus") is True:
                    tracelist = []
                    busid = bus_trace(pin_data.get("pin"), tracelist)
                    plugin_instance.tracelist = tracelist
                    plugin_instance.busid = busid

        for plugin_instance in self.plugin_instances:
            if hasattr(plugin_instance, "update_system_setup"):
                plugin_instance.update_system_setup(self)

        # expansion mapping after plugin load
        expansion_mapping = {}
        for plugin_instance in self.plugin_instances:
            if plugin_instance.TYPE == "expansion":
                for exp_pin in plugin_instance.expansion_inputs():
                    source = f"{plugin_instance.instances_name}:{exp_pin}"
                    expansion_mapping[source] = exp_pin
                for exp_pin in plugin_instance.expansion_outputs():
                    source = f"{plugin_instance.instances_name}:{exp_pin}"
                    expansion_mapping[source] = exp_pin
            else:
                for gpio_pin, gpio_data in plugin_instance.PINDEFAULTS.items():
                    if "pin" not in gpio_data:
                        continue
                    source = f"{plugin_instance.instances_name}:{gpio_pin}"

        for n in range(5):
            # breakout plugins
            for plugin_instance in self.plugin_instances:
                for gpio_pin, gpio_data in plugin_instance.PINDEFAULTS.items():
                    if "source" in gpio_data:
                        source = f"{plugin_instance.instances_name}:{gpio_pin}"

                        # pins of sub plugins
                        if gpio_pin in plugin_instance.PINDEFAULTS and gpio_data["source"].startswith(f"{plugin_instance.instances_name}_"):
                            self.pin_mapping[source] = self.pin_mapping.get(gpio_data["source"], gpio_data["source"])
                            continue

                        if gpio_data["source"] not in plugin_instance.PINDEFAULTS:
                            continue
                        target = plugin_instance.PINDEFAULTS[gpio_data["source"]]
                        if target:
                            target_pin = plugin_instance.plugin_setup.get("pins", {}).get(gpio_data["source"], {}).get("pin")
                            self.pin_mapping[source] = self.pin_mapping.get(target_pin, target_pin)

        for plugin_instance in self.plugin_instances:
            for gpio_pin, gpio_data in plugin_instance.PINDEFAULTS.items():
                target = gpio_data.get("pin")
                if target:
                    source = f"{plugin_instance.instances_name}:{gpio_pin}"
                    self.pin_mapping[source] = target

        for n in range(5):
            # cleaning slot-pins (breakout-pins)
            for plugin_instance in self.plugin_instances:
                for pin_name in list(plugin_instance.PINDEFAULTS):
                    if pin_name not in plugin_instance.PINDEFAULTS:
                        continue
                    ptype = plugin_instance.PINDEFAULTS[pin_name].get("type", [])
                    if "BREAKOUT" in ptype:
                        del plugin_instance.PINDEFAULTS[pin_name]

        # update plugin pins
        for n in range(5):
            for plugin in self.config["plugins"]:
                for pin_name, pin_data in plugin.get("pins", {}).items():
                    if "pin" in pin_data and pin_data["pin"] in self.pin_mapping:
                        pin_data["pin"] = self.pin_mapping[pin_data["pin"]]

        self.generator_linuxcnc = LinuxCNC(self)

        # check names
        varnames = {}
        for plugin_instance in self.plugin_instances:
            for signal_name, signal_config in plugin_instance.signals().items():
                varname = signal_config["varname"]
                if varname not in varnames:
                    varnames[varname] = plugin_instance.instances_name
                else:
                    log(f"ERROR: varname already exists: {varname} ({plugin_instance.instances_name} / {varnames[varname]})")

    def info(self):
        jdata = self.config["jdata"]
        name = jdata.get("name").replace(" ", "_")
        output = [f"RIO - {name}"]
        output.append("")
        for name in ("description", "gui", "protocol"):
            value = jdata.get(name)
            if value:
                output.append(f"{name.title()}: {value}")
        output.append(f"Configuration: {self.config['json_file']}")
        output.append("")

        protocol = jdata.get("protocol", "SPI")
        if protocol == "UDP":
            ip = "192.168.10.194"
            port = 2390
            for plugin_instance in self.plugin_instances:
                if plugin_instance.TYPE == "interface":
                    ip = plugin_instance.plugin_setup.get("ip", plugin_instance.option_default("ip", ip))
                    port = plugin_instance.plugin_setup.get("port", plugin_instance.option_default("port", port))
            ip = self.config["jdata"].get("ip", ip)
            port = self.config["jdata"].get("port", port)
            dst_port = self.config["jdata"].get("dst_port", port)
            output.append("UDP-Configuration:")
            output.append(f"  Target-IP: {ip}")
            output.append(f"  Target-Port: {dst_port}")
            output.append("")

        output.append("Plugins:")
        plugins = {}
        for plugin in self.config.get("plugins", []):
            ptype = plugin["type"]
            if ptype not in plugins:
                plugins[ptype] = 0
            plugins[ptype] += 1
        for plugin, num in plugins.items():
            output.append(f"  {plugin} ({num}x)")
        output.append("")

        output.append("")
        return "\n".join(output)

    def get_path(self, path):
        if os.path.exists(path):
            return path
        if os.path.exists(os.path.join(riocore_path, path)):
            return os.path.join(riocore_path, path)
        log(f"path not found: {path} or {os.path.join(riocore_path, path)}")
        sys.exit(1)

    def load_config(self, configuration, output_path=None):
        project = {}
        project["json_path"] = ""

        if output_path is None:
            output_path = "Output"
        # project["config"] = configuration
        if isinstance(configuration, dict):
            project = {"jdata": configuration}
            project["json_file"] = None
            project["json_path"] = ""
        elif isinstance(configuration, str) and configuration[0] == "{":
            project = {"jdata": json.loads(configuration)}
            project["json_file"] = None
            project["json_path"] = ""
        else:
            if not os.path.isfile(configuration):
                log("")
                log(f"this is not a file: {configuration}")
                log("")
                sys.exit(1)
            try:
                with open(configuration) as f:
                    data = f.read()
            except OSError as err:
                log("")
                log(err)
                log("")
                sys.exit(1)

            try:
                project["jdata_str"] = data
                project["jdata"] = json.loads(data)
            except ValueError as err:
                log("")
                log(f"JSON error: {err}")
                log("please check your json syntax")
                log("")
                sys.exit(1)
            project["json_file"] = configuration
            project["json_path"] = os.path.dirname(configuration)

        project["plugins"] = copy.deepcopy(project["jdata"].get("plugins", []))

        self.pin_mapping = {}
        self.config = project
        self.config["pin_mapping"] = self.pin_mapping
        self.config["output_path"] = os.path.join(output_path, project["jdata"]["name"].replace(" ", "_"))
        self.config["name"] = project["jdata"]["name"].replace(" ", "_")
        self.config["json_path"] = project["json_path"]

    def generator(self, preview=False):
        self.generator_linuxcnc.generator(preview=preview)
        documentation(self)
        if self.config["json_file"]:
            target = os.path.join(self.config["output_path"], ".config.json")
            shutil.copy(self.config["json_file"], target)


class PluginImages:
    bitout = ["relay", "ssr", "ssr2a", "led", "led_r", "led_g", "led_b", "led_y", "smdled", "smdled_r", "smdled_g", "smdled_b", "smdled_y", "spindle500w", "compressor", "vacuum", "valve", "dinrailplug", "motor"]
    bitin = ["proximity", "estop", "estop2", "probe", "switch", "opto", "smdbutton", "touchprobe", "toggleswitch", "mbutton"]
    stepdir = ["stepper", "servo42", "stepstick", "servo", "clstepper"]
    pwmout = ["spindle500w", "laser", "led"]
    encoders = ["encoder", "encoder_optical", "jogwheel", "knob1"]
    images = {}

    def __init__(self):
        self.images = json.loads(open(os.path.join(riocore_path, "files", "images", "pins.json"), "r").read())

    def kicad(self, plugin, node_type=None):
        result = {}
        images = json.loads(open(os.path.join(riocore_path, "kicad-images.json"), "r").read()).get(plugin) or {}
        for name, data in images.items():
            if data["info"]["node_type"] and node_type != data["info"]["node_type"]:
                continue
            result[name] = data
        return result

    def get(self, image):
        if image and hasattr(self, image):
            return getattr(self, image)()
        return self.images.get(image)

    def wled(self):
        setup = {"image": "wled.png", "pins": [(10, 36)], "signals": []}
        px = 50
        for led in range(3):
            py = 10
            for color in range(3):
                setup["signals"].append((px, py))
                py += 26
            px += 137
        return setup

    def wled1(self):
        setup = {"image": "wled1.png", "pins": [(10, 18)], "signals": []}
        px = 50
        for led in range(3):
            py = 10
            for color in range(3):
                setup["signals"].append((px, py))
                py += 26
            px += 137
        return setup
