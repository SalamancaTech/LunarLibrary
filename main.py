from ursina import *
from ursina.prefabs.first_person_controller import FirstPersonController
import json
import atexit
import uuid
import sys
import os
import traceback
from datetime import datetime
from collections import deque
import logging
import time

# --- Application Setup ---
app = Ursina()

# --- Window Configuration ---
window.fullscreen = True
salamanca_tech_watermark = Text(
    text='SalamancaTech',
    parent=camera.ui,
    position=window.bottom_left + Vec2(0.01, 0.01),
    origin=(-0.5, -0.5),
    scale=1.5,
    alpha=0.4
)

# --- Global Configuration ---
ARCHITECT_MODE_ENABLED = True
BASE_SCENE_FILE = 'scene_log_2025-10-07_14-45-06.json'
MASTER_SCENE_FILE = 'master_scene.json'
LOGS_DIRECTORY = 'logs'
ASSETS_MODELS_DIR = 'assets/models'
ASSETS_TEXTURES_DIR = 'assets/textures'

# --- Global Game Variables ---
scene_objects = []
scene_objects_dict = {}
paused = False
start_time = datetime.now()
object_name_counts = {}
event_history = deque(maxlen=20)
MODE_STANDARD, MODE_CREATE, MODE_EDIT, MODE_SELECTION = 0, 1, 2, 3
mode_names = {MODE_STANDARD: "STANDARD", MODE_CREATE: "CREATE", MODE_EDIT: "EDIT", MODE_SELECTION: "SELECTION"}
current_mode = MODE_STANDARD
available_models = {}
available_textures = {}

# --- Logging and Error Handling ---
def setup_logging():
    os.makedirs(LOGS_DIRECTORY, exist_ok=True)
    log_time = start_time.strftime("%Y-%m-%d_%H-%M-%S")
    session_log_filename = os.path.join(LOGS_DIRECTORY, f"session_log_{log_time}.txt")
    logging.basicConfig(
        level=logging.INFO,
        format='[%(asctime)s] %(message)s',
        datefmt='%H:%M:%S',
        handlers=[logging.FileHandler(session_log_filename), logging.StreamHandler(sys.stdout)]
    )
    logging.info("Session logging initialized.")

def log_event(description):
    logging.info(description)
    event_history.append(f"[{datetime.now().strftime('%H:%M:%S')}] {description}")

def log_error(exc_type, exc_value, exc_traceback):
    log_time = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    log_filename = os.path.join(LOGS_DIRECTORY, f"error_log_{log_time}.txt")
    with open(log_filename, 'w') as f:
        f.write(f"Luna Library Error Report\nSession Start: {start_time.strftime('%Y-%m-%d_%H-%M-%S')}\nError Time: {log_time}\n\n")
        f.write("--- Recent Events ---\n")
        for event in event_history: f.write(f"{event}\n")
        f.write("\n--- Python Traceback ---\n")
        traceback.print_exception(exc_type, exc_value, exc_traceback, file=f)
    print(f"An unhandled error occurred. Detailed report saved to {log_filename}")

sys.excepthook = log_error

# --- Asset Discovery ---
def discover_assets():
    log_event("Starting model discovery...")
    global available_models
    root_dir = ASSETS_MODELS_DIR
    asset_tree = {}
    if not os.path.exists(root_dir):
        log_event(f"Warning: Models directory not found at '{root_dir}'.")
        available_models = asset_tree
        return

    for dirpath, _, filenames in os.walk(root_dir):
        for filename in filenames:
            if filename.lower().endswith('.glb'):
                asset_name = os.path.basename(dirpath)
                relative_path_to_asset_folder = os.path.relpath(dirpath, root_dir)
                
                menu_path = os.path.dirname(relative_path_to_asset_folder)
                path_parts = menu_path.split(os.sep) if menu_path and menu_path != '.' else []

                current_level = asset_tree
                for part in path_parts:
                    current_level = current_level.setdefault(part, {})
                
                full_path = os.path.join(dirpath, filename)
                normalized_path = full_path.replace(os.sep, '/')
                final_path = os.path.splitext(normalized_path)[0]
                current_level[asset_name] = final_path
                break
    available_models = asset_tree
    log_event("Model discovery finished.")


def discover_textures():
    log_event("Starting texture discovery...")
    global available_textures
    root_dir = ASSETS_TEXTURES_DIR
    asset_tree = {}
    if not os.path.exists(root_dir):
        log_event(f"Warning: Textures directory not found at '{root_dir}'.")
        available_textures = asset_tree
        return

    for dirpath, _, filenames in os.walk(root_dir):
        for filename in filenames:
            if any(filename.lower().endswith(ext) for ext in ['.png', '.jpg', '.jpeg']):
                asset_name = os.path.splitext(filename)[0]
                relative_path = os.path.relpath(dirpath, root_dir)
                path_parts = relative_path.split(os.sep) if relative_path and relative_path != '.' else []

                current_level = asset_tree
                for part in path_parts:
                    current_level = current_level.setdefault(part, {})
                
                full_path = os.path.join(dirpath, filename)
                normalized_path = full_path.replace(os.sep, '/')
                current_level[asset_name] = normalized_path
    available_textures = asset_tree
    log_event("Texture discovery finished.")

# --- Object & Class Definitions ---
class EditableCube(Entity):
    def __init__(self, **kwargs):
        object_id = kwargs.pop('object_id', uuid.uuid4())
        saved_model_path = kwargs.pop('saved_model_path', 'cube')
        texture_scale_multiplier = kwargs.pop('texture_scale_multiplier', 1.0)
        saved_texture_path = kwargs.pop('saved_texture_path', None)
        note = kwargs.pop('note', None)
        is_selectable = kwargs.pop('is_selectable', True)
        is_new = kwargs.pop('is_new', True)

        if 'collider' not in kwargs:
            kwargs['collider'] = 'box'
        if saved_texture_path:
            kwargs['texture'] = saved_texture_path
        
        if 'texture' in kwargs and 'color' not in kwargs:
            kwargs['color'] = color.white

        super().__init__(**kwargs)

        self.object_id = object_id
        self.model_name = saved_model_path
        self.texture_scale_multiplier = texture_scale_multiplier
        self.note = note
        self.is_selectable = is_selectable
        self.is_new = is_new

        if self.texture: self.texture_name = self.texture.name
        else: self.texture = 'white_cube'; self.texture_name = 'white_cube'; log_event(f"Warning: Texture for {self.name} failed to load. Defaulting.")
        
        self.selected = False
        self.mark = None
        if 'name' not in kwargs: self.name = self.get_unique_name('Cube')

    def update_texture_scale(self):
        if self.model_name == 'cube':
            s = sorted([abs(self.scale.x), abs(self.scale.y), abs(self.scale.z)], reverse=True)
            new_scale_x, new_scale_y = s[0] * self.texture_scale_multiplier, s[1] * self.texture_scale_multiplier
            self.texture_scale = (new_scale_x, new_scale_y)
            log_event(f"Updated texture scale for '{self.name}' to {(round(new_scale_x, 2), round(new_scale_y, 2))} (multiplier: {self.texture_scale_multiplier:.2f})")

    def get_unique_name(self, base_name):
        if base_name in object_name_counts: object_name_counts[base_name] += 1; return f"{base_name}_{object_name_counts[base_name]}"
        else: object_name_counts[base_name] = 0; return base_name

    def select(self):
        self.selected = True
        log_event(f"Selected object: {self.name}")
        if architect_tools: architect_tools.update_object_color(self)
        
    def deselect(self):
        self.selected = False
        log_event(f"Deselected object: {self.name}")
        if architect_tools: architect_tools.update_object_color(self)

# --- Architect Mode Class ---
class ArchitectTools(Entity):
    EDIT_TYPE_NONE, EDIT_TYPE_MOVE, EDIT_TYPE_ROTATE, EDIT_TYPE_SCALE, EDIT_TYPE_ANCHOR, EDIT_TYPE_NAME, EDIT_TYPE_TEXTURE_SCALE = 0, 1, 2, 3, 4, 5, 6
    edit_type_names = { EDIT_TYPE_NONE: "None", EDIT_TYPE_MOVE: "Move", EDIT_TYPE_ROTATE: "Rotate", EDIT_TYPE_SCALE: "Scale",
                        EDIT_TYPE_ANCHOR: "Set Anchor/Reset", EDIT_TYPE_NAME: "Rename", EDIT_TYPE_TEXTURE_SCALE: "Scale Texture" }

    SELECTION_SUBMODE_SELECTABLE = 0
    SELECTION_SUBMODE_MARKS = 1
    selection_sub_mode_names = {SELECTION_SUBMODE_SELECTABLE: "Selectable", SELECTION_SUBMODE_MARKS: "Marks"}

    def __init__(self):
        super().__init__()
        self.selected_objects = []
        self.context_menu = None; self.edit_type = self.EDIT_TYPE_NONE
        self.anchor_visualizer = Entity(model='sphere', color=color.pink, scale=0.1, enabled=False, collider=None, ignore=True)
        self.selected_object_name_ui = Text(position=window.top, origin=(0, 0.5), scale=1.5, y=-.02, enabled=False)
        self.review_note_display = Text(position=window.top, origin=(0, 0.5), scale=1.2, y=-.05, enabled=False, color=color.yellow)
        self.name_input_field = InputField(enabled=False, y=-.2); self.confirm_name_button = Button(text='Confirm', color=color.azure, enabled=False, scale=(.2, .05), y=-.28)
        self.name_input_field.on_submit = self.submit_name; self.confirm_name_button.on_click = self.submit_name
        self.review_note_panel = Entity(parent=camera.ui, enabled=False, scale=(.5, .2), model='quad', color=color.dark_gray)
        self.review_note_field = InputField(parent=self.review_note_panel, scale=(.95, .3), y=.25)
        Button(parent=self.review_note_panel, text='Confirm', color=color.azure, scale=(.45, .2), on_click=self.submit_review_note, x=-.25, y=-.2)
        Button(parent=self.review_note_panel, text='Cancel', color=color.orange, scale=(.45, .2), on_click=self.cancel_review_note, x=.25, y=-.2)
        self.change_log_objects = {}; atexit.register(self.update_master_scene_on_exit)
        self.instructions = Text(parent=camera.ui, text="[TAB] Mode | [ESC] Pause/Deselect | [R] Refine | [T] Sub-Mode", position=window.top_left, origin=(-0.5, 0.5), scale=0.75)
        self.mode_indicator_ui = Text(parent=camera.ui, position=window.top, origin=(0, 0.5), text=''); self.update_mode_indicator()
        self.asset_browser_menu = None
        self.is_switching_menus = False
        self.clipboard_object = None
        self.clipboard_texture = None
        self.refine_mode_active = False
        self.creation_template = {'model': 'cube','texture': 'white_cube','scale': Vec3(1,1,1),'rotation': Vec3(0,0,0),'origin': Vec3(0,0,0),'texture_scale_multiplier': 1.0}
        self.selection_sub_mode = self.SELECTION_SUBMODE_SELECTABLE
        self.pause_menu = None
        self.active_prompt = None
        
    @property
    def primary_selection(self): return self.selected_objects[-1] if self.selected_objects else None
    
    @property
    def is_menu_active(self):
        return bool(self.context_menu or self.asset_browser_menu or self.name_input_field.enabled or self.review_note_panel.enabled or self.pause_menu)

    def add_to_selection(self, entity):
        if entity not in self.selected_objects: self.selected_objects.append(entity); entity.select(); self.update_selection_ui()
    def remove_from_selection(self, entity):
        if entity in self.selected_objects: self.selected_objects.remove(entity); entity.deselect(); self.update_selection_ui()
    def clear_selection(self):
        for obj in list(self.selected_objects): obj.deselect()
        self.selected_objects.clear(); self.update_selection_ui()

    def update_selection_ui(self):
        if not self.selected_objects:
            self.selected_object_name_ui.enabled = self.review_note_display.enabled = self.anchor_visualizer.enabled = False
        elif len(self.selected_objects) == 1:
            primary = self.primary_selection
            display_text = f"Selected: {primary.name}"
            if primary.mark == 'delete': display_text += " (Marked for Deletion)"
            self.selected_object_name_ui.text = display_text; self.selected_object_name_ui.enabled = True
            self.review_note_display.text = f"Note: {primary.note}" if primary.note else ""; self.review_note_display.enabled = bool(primary.note)
            self.update_anchor_visualizer()
        else:
            self.selected_object_name_ui.text = f"Selected: {len(self.selected_objects)} objects"; self.selected_object_name_ui.enabled = True
            self.review_note_display.enabled = False; self.anchor_visualizer.enabled = False

    def create_object(self, position):
        template = self.creation_template
        new_obj = EditableCube(position=position,saved_model_path=template['model'],model=template['model'],saved_texture_path=template['texture'],scale=Vec3(template['scale']),rotation=Vec3(template['rotation']),origin=Vec3(template['origin']),texture_scale_multiplier=template['texture_scale_multiplier'])
        new_obj.update_texture_scale(); scene_objects.append(new_obj); scene_objects_dict[new_obj.object_id] = new_obj
        log_event(f"Created new object '{new_obj.name}' at {position} using template.")


    def submit_name(self):
        if self.primary_selection and self.name_input_field.text:
            old_name = self.primary_selection.name; self.primary_selection.name = self.primary_selection.get_unique_name(self.name_input_field.text)
            self.update_selection_ui(); log_event(f"Renamed '{old_name}' to '{self.primary_selection.name}'")
        self.name_input_field.text = ''; self.name_input_field.enabled = False; self.confirm_name_button.enabled = False
        if not paused: mouse.locked = True; player.enabled = True

    def update_anchor_visualizer(self):
        if self.primary_selection: self.anchor_visualizer.world_position = self.primary_selection.world_position; self.anchor_visualizer.enabled = True
        else: self.anchor_visualizer.enabled = False

    def close_all_menus(self, including_pause=False):
        if self.context_menu: destroy(self.context_menu, delay=time.dt); self.context_menu = None
        if self.asset_browser_menu: destroy(self.asset_browser_menu, delay=time.dt); self.asset_browser_menu = None
        if self.active_prompt: destroy(self.active_prompt, delay=time.dt); self.active_prompt = None
        if including_pause and self.pause_menu: destroy(self.pause_menu, delay=time.dt); self.pause_menu = None
        
        if not self.is_menu_active:
            invoke(self.release_mouse, delay=time.dt*2)

    def release_mouse(self):
        if not paused and not self.is_menu_active:
             player.enabled = True; mouse.locked = True
    
    def update_object_color(self, obj):
        if not isinstance(obj, EditableCube): return

        if obj.selected:
            obj.color = color.lime
            return

        if current_mode == MODE_SELECTION:
            if self.selection_sub_mode == self.SELECTION_SUBMODE_SELECTABLE:
                obj.color = color.white if obj.is_selectable else color.red
            elif self.selection_sub_mode == self.SELECTION_SUBMODE_MARKS:
                if obj.mark == 'delete':
                    obj.color = color.red
                elif obj.mark == 'review':
                    obj.color = color.yellow
                elif obj.is_new:
                    if obj.mark == 'implement':
                        obj.color = color.green
                    else:
                        obj.color = color.white
                else: 
                    obj.color = color.blue
        else:
            obj.color = color.white

    def update_all_object_colors(self):
        for obj in scene_objects:
            self.update_object_color(obj)

    def update_mode_indicator(self):
        mode_text = f"Mode: {mode_names[current_mode]}"
        if current_mode == MODE_EDIT:
            if self.edit_type != self.EDIT_TYPE_NONE: mode_text += f" / {self.edit_type_names[self.edit_type]}"
            if self.refine_mode_active: mode_text += " / Refine"
        elif current_mode == MODE_SELECTION:
            mode_text += f" / {self.selection_sub_mode_names[self.selection_sub_mode]}"
        self.mode_indicator_ui.text = mode_text

    def submit_review_note(self):
        if not self.selected_objects: return
        note_text = self.review_note_field.text
        for obj in self.selected_objects: self.mark_object(obj, 'review'); obj.note = note_text
        log_event(f"Added/Updated note for {len(self.selected_objects)} objects."); self.update_selection_ui(); self.cancel_review_note()

    def cancel_review_note(self):
        self.review_note_panel.enabled = False
        if not paused: player.enabled = True; mouse.locked = True

    def set_edit_mode_and_close_menu(self, mode):
        if not self.selected_objects: return
        log_event(f"Context menu selection: {self.edit_type_names.get(mode, 'Unknown')}")
        if mode == self.EDIT_TYPE_ANCHOR:
            for obj in self.selected_objects:
                if obj.origin != Vec3(0,0,0): center_point_world = obj.bounds.center; obj.origin = (0,0,0); obj.position = center_point_world
            log_event(f"Reset anchor for {len(self.selected_objects)} objects."); self.update_anchor_visualizer(); self.edit_type = self.EDIT_TYPE_NONE
        else:
            self.edit_type = mode
            if self.edit_type == self.EDIT_TYPE_NAME:
                if len(self.selected_objects) == 1: self.name_input_field.enabled = True; self.confirm_name_button.enabled = True; mouse.locked = False; player.enabled = False
                else: log_event("Cannot rename multiple objects at once."); self.edit_type = self.EDIT_TYPE_NONE
        self.update_mode_indicator(); self.close_all_menus()

    def open_asset_browser(self, asset_type, on_select_callback, current_path=None):
        self.is_switching_menus = True; invoke(setattr, self, 'is_switching_menus', False, delay=time.dt * 2); self.close_all_menus()
        if asset_type == 'model': discover_assets(); asset_tree = available_models
        else: discover_textures(); asset_tree = available_textures
        current_path = current_path or []; current_level_dict = asset_tree
        for part in current_path: current_level_dict = current_level_dict[part]
        button_dict = {}
        for name, value in sorted(current_level_dict.items()):
            if isinstance(value, dict): button_dict[f"> {name}"] = Func(self.open_asset_browser, asset_type, on_select_callback, current_path + [name])
            else: button_dict[name] = Func(on_select_callback, value)
        if current_path: button_dict['< Back'] = Func(self.open_asset_browser, asset_type, on_select_callback, current_path[:-1])
        else: button_dict['Cancel'] = self.close_all_menus
        self.asset_browser_menu = ButtonList(button_dict, parent=camera.ui); player.enabled = False; mouse.locked = False
        
    def swap_model(self, model_path):
        if not self.selected_objects: return
        log_event(f"Attempting to swap model for {len(self.selected_objects)} objects with '{model_path}'.")
        try:
            for obj in self.selected_objects:
                new_mesh = load_model(model_path)
                if new_mesh: obj.model = new_mesh; obj.model_name = model_path; obj.collider = 'mesh'; obj.scale = Vec3(1,1,1); obj.rotation = Vec3(0,0,0); obj.origin = Vec3(0,0,0); obj.update_texture_scale()
                else: log_event(f"Warning: load_model failed for '{model_path}'.")
        except Exception as e: log_event(f"ERROR: Failed to swap model with '{model_path}'. Error: {e}")
        finally: self.close_all_menus()
        
    def swap_texture(self, texture_path):
        if not self.selected_objects: return
        log_event(f"Swapping texture for {len(self.selected_objects)} objects to '{texture_path}'.")
        try:
            for obj in self.selected_objects:
                loaded_texture = load_texture(texture_path)
                if loaded_texture is None: raise ValueError("load_texture returned None.")
                obj.texture = loaded_texture; obj.texture_name = texture_path
                if isinstance(obj, EditableCube): obj.update_texture_scale()
        except Exception as e:
            log_event(f"ERROR: Failed to swap texture with '{texture_path}'. Error: {e}")
            for obj in self.selected_objects: obj.texture = 'white_cube'; obj.texture_name = 'white_cube'
        finally: self.close_all_menus()

    def set_creation_template(self, entity):
        if not isinstance(entity, EditableCube): return
        self.creation_template = {'model': entity.model_name,'texture': entity.texture_name,'scale': entity.scale,'rotation': entity.rotation,'origin': entity.origin,'texture_scale_multiplier': entity.texture_scale_multiplier}
        log_event(f"Creation template set from object '{entity.name}'."); self.close_all_menus()

    def revert_creation_template(self):
        self.creation_template = {'model': 'cube','texture': 'white_cube','scale': Vec3(1,1,1),'rotation': Vec3(0,0,0),'origin': Vec3(0,0,0),'texture_scale_multiplier': 1.0}
        log_event("Creation template reverted to default cube."); self.close_all_menus()

    def log_object_change(self, obj):
        if not isinstance(obj, EditableCube): return
        self.change_log_objects[obj.object_id] = {'id': str(obj.object_id),'name': obj.name,'mark': obj.mark,'note': obj.note,'position': list(obj.position),'rotation': list(obj.rotation),'scale': list(obj.scale),'origin': list(obj.origin),'model': obj.model_name,'texture': obj.texture_name,'texture_scale_multiplier': obj.texture_scale_multiplier if hasattr(obj, 'texture_scale_multiplier') else 1.0,'is_selectable': obj.is_selectable, 'is_new': obj.is_new}

    def mark_object(self, obj, mark_type):
        obj.mark = mark_type
        log_event(f"Marked '{obj.name}' as '{mark_type}'")
        self.log_object_change(obj)
        self.update_object_color(obj)
        self.update_selection_ui()

    def mark_selection_as(self, mark_type):
        if not self.selected_objects: return
        log_event(f"Marking {len(self.selected_objects)} objects as '{mark_type}'.")
        for obj in self.selected_objects:
            if mark_type == 'review' and not obj.note:
                obj.note = ""
            self.mark_object(obj, mark_type)
        self.clear_selection()
        self.close_all_menus()

    # --- New Pause Menu and Scene Management Functions ---
    def toggle_pause(self):
        global paused
        paused = not paused
        player.enabled = not paused
        mouse.locked = not paused
        log_event(f"Game Paused: {paused}")

        if paused:
            self.pause_menu = Entity(parent=camera.ui, model='quad', scale=(.3, .5), color=color.dark_gray.tint(-.2))
            ButtonList(
                parent=self.pause_menu,
                button_dict={
                    "Resume": self.toggle_pause,
                    "New Scene": self.new_scene_and_resume,
                    "Clear Current Scene": self.clear_scene_and_resume,
                    "Save Scene": self.prompt_for_save,
                    "Load Scene": self.prompt_for_load,
                },
                button_args={'scale': (.8, .15), 'text_scale': 1.5}
            )
        else:
            self.close_all_menus(including_pause=True)
    
    def new_scene_and_resume(self):
        global MASTER_SCENE_FILE
        clear_all_editable_objects()
        MASTER_SCENE_FILE = 'master_scene.json'
        log_event("Started new scene, master file reset.")
        if self.pause_menu: self.toggle_pause()

    def clear_scene_and_resume(self):
        clear_all_editable_objects()
        log_event("Cleared current scene view.")
        if self.pause_menu: self.toggle_pause()

    def prompt_for_save(self):
        if self.pause_menu: self.pause_menu.enabled = False
        self.active_prompt = Entity(parent=camera.ui, model='quad', scale=(.4, .3), color=color.dark_gray)
        Text("Save Scene As:", parent=self.active_prompt, y=0.35)
        save_input = InputField(parent=self.active_prompt, y=0.1)
        
        def do_save():
            filename = save_input.text
            if not filename.lower().endswith('.json'):
                filename += '.json'
            self.save_scene_to_file(filename)
            self.cancel_prompt()

        def self_destruct_and_resume():
            self.cancel_prompt()
            self.toggle_pause()

        Button("Save", parent=self.active_prompt, y=-0.15, scale=(.4, .2), on_click=do_save)
        Button("Cancel", parent=self.active_prompt, y=-0.35, scale=(.4, .2), on_click=self.cancel_prompt)

    def cancel_prompt(self):
        if self.active_prompt: destroy(self.active_prompt); self.active_prompt = None
        if self.pause_menu: self.pause_menu.enabled = True

    def save_scene_to_file(self, filename):
        data = get_scene_save_data()
        try:
            with open(filename, 'w') as f:
                json.dump(data, f, indent=4)
            log_event(f"Scene successfully saved to '{filename}'.")
        except Exception as e:
            log_event(f"ERROR: Failed to save scene to '{filename}'. Error: {e}")
        self.toggle_pause()

    def prompt_for_load(self):
        if self.pause_menu: self.pause_menu.enabled = False
        self.active_prompt = Entity(parent=camera.ui, model='quad', scale=(.5, .7), color=color.dark_gray)
        
        files = [f for f in os.listdir('.') if f.lower().endswith('.json')]
        if not files:
            Text("No .json scene files found in this directory.", parent=self.active_prompt)
            Button("Cancel", parent=self.active_prompt, y=-0.3, on_click=self.cancel_prompt)
            return

        button_dict = {file: Func(self.load_scene_from_file, file) for file in files}
        button_dict["Cancel"] = self.cancel_prompt
        ButtonList(button_dict, parent=self.active_prompt, button_args={'scale': (.95, .1), 'text_scale': 1.2})

    def load_scene_from_file(self, filename):
        global MASTER_SCENE_FILE, paused
        log_event(f"Attempting to load scene: {filename}")
        clear_all_editable_objects()
        load_scene(filename)
        MASTER_SCENE_FILE = filename
        self.update_all_object_colors()
        
        # Manually unpause and clean UI
        paused = False
        player.enabled = True
        mouse.locked = True
        self.close_all_menus(including_pause=True)
        log_event(f"Scene '{filename}' loaded and set as master.")

    def update(self):
        if self.primary_selection and self.anchor_visualizer.enabled: self.anchor_visualizer.world_position = self.primary_selection.world_position
        if self.edit_type == self.EDIT_TYPE_MOVE and self.primary_selection and held_keys['left alt']:
            if mouse.hovered_entity and mouse.hovered_entity not in self.selected_objects:
                primary = self.primary_selection; target_pos = mouse.world_point + mouse.normal * 0.01
                delta = target_pos - primary.position
                for obj in self.selected_objects: obj.position += delta

    def input(self, key):
        global current_mode, paused
        
        if key == 'escape':
            # If a non-pause menu is open, close it first.
            if self.is_menu_active and not self.pause_menu:
                self.close_all_menus()
                return
            # Otherwise, toggle the pause state and its menu.
            self.toggle_pause()
            return
            
        if self.is_menu_active and key == 'left mouse down' and (not mouse.hovered_entity or not mouse.hovered_entity.has_ancestor(camera.ui)): self.close_all_menus()
        if self.is_menu_active: return
            
        if key == 'r' and current_mode == MODE_EDIT: self.refine_mode_active = not self.refine_mode_active; log_event(f"Refine mode {'activated' if self.refine_mode_active else 'deactivated'}."); self.update_mode_indicator()

        if key == 't' and current_mode == MODE_SELECTION:
            self.selection_sub_mode = (self.selection_sub_mode + 1) % len(self.selection_sub_mode_names)
            log_event(f"Selection sub-mode switched to: {self.selection_sub_mode_names[self.selection_sub_mode]}")
            self.clear_selection()
            self.update_all_object_colors()
            self.update_mode_indicator()

        if held_keys['control'] and self.primary_selection:
            if key == 'c':
                if held_keys['left shift']: self.clipboard_texture = { 'texture': self.primary_selection.texture_name, 'texture_scale_multiplier': self.primary_selection.texture_scale_multiplier }; log_event(f"Copied texture from {self.primary_selection.name}")
                else: self.clipboard_object = { 'model': self.primary_selection.model_name, 'texture': self.primary_selection.texture_name, 'scale': self.primary_selection.scale, 'rotation': self.primary_selection.rotation, 'origin': self.primary_selection.origin, 'texture_scale_multiplier': self.primary_selection.texture_scale_multiplier }; log_event(f"Copied object: {self.primary_selection.name}")
            if key == 'v':
                if held_keys['left shift']:
                    if self.clipboard_texture: self.swap_texture(self.clipboard_texture['texture'])
                elif self.clipboard_object:
                    pos = player.position + player.forward * 3
                    new_obj = EditableCube(saved_model_path=self.clipboard_object['model'], saved_texture_path=self.clipboard_object['texture'], position=pos, scale=self.clipboard_object['scale'], rotation=self.clipboard_object['rotation'], origin=self.clipboard_object['origin'], texture_scale_multiplier=self.clipboard_object['texture_scale_multiplier'])
                    scene_objects.append(new_obj); scene_objects_dict[new_obj.object_id] = new_obj; log_event("Pasted new object from clipboard.")
        
        if key == 'tab': 
            current_mode = (current_mode + 1) % 4
            log_event(f"Mode switched to: {mode_names[current_mode]}")
            self.clear_selection(); self.edit_type = self.EDIT_TYPE_NONE; self.refine_mode_active = False
            self.close_all_menus()
            self.update_all_object_colors()
            self.update_mode_indicator()
        
        if key == 'left mouse down':
            if not mouse.hovered_entity or mouse.hovered_entity.has_ancestor(camera.ui): 
                self.clear_selection(); return

            target = mouse.hovered_entity
            if isinstance(target, EditableCube) and not getattr(target, 'destroyed', False):
                if current_mode == MODE_SELECTION:
                    if self.selection_sub_mode == self.SELECTION_SUBMODE_SELECTABLE:
                        target.is_selectable = True; log_event(f"'{target.name}' marked as SELECTABLE."); self.update_object_color(target)
                    elif self.selection_sub_mode == self.SELECTION_SUBMODE_MARKS:
                        mark_type = None
                        if held_keys['left shift']: mark_type = 'implement'
                        elif held_keys['left control']: mark_type = 'delete'
                        elif held_keys['left alt']:
                            self.clear_selection(); self.add_to_selection(target)
                            for obj in self.selected_objects: self.mark_object(obj, 'review')
                            self.review_note_panel.enabled = True; player.enabled = False; mouse.locked = False; return
                        
                        if mark_type: self.mark_object(target, mark_type)
                        else:
                            if held_keys['shift']: self.add_to_selection(target)
                            elif target not in self.selected_objects: self.clear_selection(); self.add_to_selection(target)

                elif current_mode == MODE_EDIT and target.is_selectable:
                    if held_keys['left shift']: self.add_to_selection(target)
                    elif held_keys['left control']: self.remove_from_selection(target)
                    elif target not in self.selected_objects: self.clear_selection(); self.add_to_selection(target)
                else: self.clear_selection()
            else: self.clear_selection()

        if key == 'c' and current_mode == MODE_CREATE and mouse.hovered_entity: self.create_object(mouse.world_point + mouse.normal * 0.5)

        if key == 'right mouse down':
            target = mouse.hovered_entity
            if not target or not isinstance(target, EditableCube): return

            if current_mode == MODE_SELECTION:
                if self.selection_sub_mode == self.SELECTION_SUBMODE_SELECTABLE:
                    target.is_selectable = False; log_event(f"'{target.name}' marked as UNSELECTABLE."); self.update_object_color(target)
                elif self.selection_sub_mode == self.SELECTION_SUBMODE_MARKS:
                    if target not in self.selected_objects: self.clear_selection(); self.add_to_selection(target)
                    if self.selected_objects:
                        player.enabled = False; mouse.locked = False
                        self.context_menu = Entity(parent=camera.ui, position=mouse.position, origin=(-.5, .5))
                        button_dict = {'Mark for Addition': Func(self.mark_selection_as, 'implement'),'Mark for Review': Func(self.mark_selection_as, 'review'),'Mark for Deletion': Func(self.mark_selection_as, 'delete')}
                        ButtonList(button_dict, parent=self.context_menu); log_event("Opened selection marking menu.")
            elif current_mode == MODE_CREATE:
                player.enabled = False; mouse.locked = False
                self.context_menu = Entity(parent=camera.ui, position=mouse.position, origin=(-.5, .5))
                button_dict = {'Copy Object': Func(self.set_creation_template, target),'Revert to Cube': Func(self.revert_creation_template)}
                ButtonList(button_dict, parent=self.context_menu); log_event("Opened creation context menu.")
            elif current_mode == MODE_EDIT and self.selected_objects:
                player.enabled = False; mouse.locked = False; self.context_menu = Entity(parent=camera.ui, position=mouse.position, origin=(-.5, .5))
                button_dict = {'Move': Func(self.set_edit_mode_and_close_menu, self.EDIT_TYPE_MOVE), 'Rotate': Func(self.set_edit_mode_and_close_menu, self.EDIT_TYPE_ROTATE),'Scale': Func(self.set_edit_mode_and_close_menu, self.EDIT_TYPE_SCALE), 'Set Anchor/Reset': Func(self.set_edit_mode_and_close_menu, self.EDIT_TYPE_ANCHOR),'Rename': Func(self.set_edit_mode_and_close_menu, self.EDIT_TYPE_NAME),'Scale Texture': Func(self.set_edit_mode_and_close_menu, self.EDIT_TYPE_TEXTURE_SCALE),'Swap Model': Func(self.open_asset_browser, 'model', self.swap_model),'Swap Texture': Func(self.open_asset_browser, 'texture', self.swap_texture)}
                ButtonList(button_dict, parent=self.context_menu); log_event("Opened context menu.")

        if key in ('scroll up', 'scroll down') and current_mode == MODE_EDIT and self.selected_objects:
            movement_multiplier = 0.25 if self.refine_mode_active else 1.0
            amount = (0.1 if key == 'scroll up' else -0.1) * movement_multiplier; rot_amount = (5 if key == 'scroll up' else -5) * movement_multiplier
            for obj in self.selected_objects:
                if self.edit_type == self.EDIT_TYPE_MOVE:
                    if held_keys['left control']: obj.z += amount
                    elif held_keys['left shift']: obj.x += amount
                    else: obj.y += amount
                elif self.edit_type == self.EDIT_TYPE_ROTATE:
                    if held_keys['left control']: obj.rotation_z += rot_amount
                    elif held_keys['left shift']: obj.rotation_x += rot_amount
                    else: obj.rotation_y += rot_amount
                elif self.edit_type == self.EDIT_TYPE_SCALE:
                    if held_keys['left alt']: obj.scale_y += amount
                    elif held_keys['left shift']: obj.scale_x += amount
                    elif held_keys['left control']: obj.scale_z += amount
                    else: obj.scale += Vec3(amount, amount, amount)
                    if isinstance(obj, EditableCube): obj.update_texture_scale()
                elif self.edit_type == self.EDIT_TYPE_TEXTURE_SCALE and isinstance(obj, EditableCube):
                        multiplier_change = (0.1 if key == 'scroll up' else -0.1) * movement_multiplier
                        obj.texture_scale_multiplier = max(0.1, obj.texture_scale_multiplier + multiplier_change); obj.update_texture_scale()
                self.log_object_change(obj)

    def update_master_scene_on_exit(self):
        if not self.change_log_objects: log_event("No changes to merge into master scene."); return
        source_file = MASTER_SCENE_FILE if os.path.exists(MASTER_SCENE_FILE) else BASE_SCENE_FILE; current_scene_data = []
        if os.path.exists(source_file):
            with open(source_file, 'r') as f:
                try: current_scene_data = json.load(f)
                except json.JSONDecodeError: log_event(f"Warning: Could not decode {source_file}. Starting fresh.")
        scene_dict = {item['id']: item for item in current_scene_data}
        for obj_id_str, change in self.change_log_objects.items():
            obj_id_key = str(obj_id_str)
            if 'mark' in change and change['mark'] == 'delete':
                if obj_id_key in scene_dict: del scene_dict[obj_id_key]
            else: change.pop('is_new', None); scene_dict[obj_id_key] = change
        new_master_data = list(scene_dict.values())
        with open(MASTER_SCENE_FILE, 'w') as f: json.dump(new_master_data, f, indent=4)
        log_event(f"Merged {len(self.change_log_objects)} changes into {MASTER_SCENE_FILE}")

# --- Player Class ---
class Player(FirstPersonController):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.gravity_enabled = False
        self.last_space_press = 0
        self.normal_speed = 5
        self.sprint_speed = 8
        self.speed = self.normal_speed
        self.gravity = 0

    def update(self):
        super().update()
        if not self.gravity_enabled:
            can_fly = True
            if ARCHITECT_MODE_ENABLED and architect_tools and current_mode == MODE_EDIT:
                disallowed_modes = [architect_tools.EDIT_TYPE_MOVE, architect_tools.EDIT_TYPE_ROTATE, architect_tools.EDIT_TYPE_SCALE]
                if architect_tools.edit_type in disallowed_modes: can_fly = False
            
            if can_fly:
                if held_keys['j']: self.y += 4.6 * time.dt
                if held_keys['n']: self.y -= 4.6 * time.dt
    
    def input(self, key):
        if key == 'space':
            current_time = time.time()
            if current_time - self.last_space_press < 0.3:
                self.gravity_enabled = not self.gravity_enabled
                self.gravity = 1 if self.gravity_enabled else 0
                log_event(f"Gravity toggled: {'ON' if self.gravity_enabled else 'OFF'}")
                self.last_space_press = 0; return
            self.last_space_press = current_time
        if architect_tools and architect_tools.is_menu_active: return
        super().input(key)

# --- Global Functions ---
def clear_all_editable_objects():
    """Destroys all EditableCube instances and clears global tracking lists."""
    log_event("Clearing all editable objects from the scene.")
    for obj in list(scene_objects):
        if isinstance(obj, EditableCube):
            destroy(obj)
    scene_objects.clear()
    scene_objects_dict.clear()
    if architect_tools:
        architect_tools.clear_selection()
    log_event("Scene cleared.")

def get_scene_save_data():
    """Serializes all editable objects into a list of dictionaries for saving."""
    data = []
    for obj in scene_objects:
        if isinstance(obj, EditableCube):
            obj_data = {
                'id': str(obj.object_id),
                'name': obj.name,
                'mark': obj.mark,
                'note': obj.note,
                'position': list(obj.position),
                'rotation': list(obj.rotation),
                'scale': list(obj.scale),
                'origin': list(obj.origin),
                'model': obj.model_name,
                'texture': obj.texture_name,
                'texture_scale_multiplier': obj.texture_scale_multiplier,
                'is_selectable': obj.is_selectable,
            }
            data.append(obj_data)
    return data

def load_scene(filename):
    if not os.path.exists(filename): log_event(f"Scene file not found: {filename}, starting new scene."); return
    with open(filename, 'r') as f:
        try: data = json.load(f)
        except json.JSONDecodeError: log_event(f"Error decoding JSON from {filename}. Starting new scene."); return

    for item_data in data:
        obj_id = uuid.UUID(item_data['id'])
        model_path_from_json, texture_path_from_json = item_data.get('model', 'cube'), item_data.get('texture', 'white_cube')
        is_selectable_from_json = item_data.get('is_selectable', True)
        obj = EditableCube(object_id=obj_id, model=model_path_from_json, saved_model_path=model_path_from_json, saved_texture_path=texture_path_from_json,
                           position=Vec3(*item_data.get('position', (0,0,0))), rotation=Vec3(*item_data.get('rotation', (0,0,0))),
                           scale=Vec3(*item_data.get('scale', (1,1,1))), origin=Vec3(*item_data.get('origin', (0,0,0))), name=item_data.get('name', 'Cube'), 
                           note=item_data.get('note', None), texture_scale_multiplier=item_data.get('texture_scale_multiplier', 1.0),
                           is_selectable=is_selectable_from_json, is_new=False)
        obj.update_texture_scale(); scene_objects.append(obj); scene_objects_dict[obj.object_id] = obj
        
        obj.mark = item_data.get('mark', None)
        if architect_tools: architect_tools.update_object_color(obj)

        base_name, _, num = obj.name.rpartition('_')
        if num.isdigit():
            count = int(num)
            if base_name in object_name_counts: object_name_counts[base_name] = max(object_name_counts.get(base_name, 0), count)
            else: object_name_counts[base_name] = count
    log_event(f"Loaded {len(data)} objects from {filename}")

# --- Scene Setup ---
ground = Entity(model='plane', scale=(50, 1, 50), color=color.dark_gray, texture='white_cube', texture_scale=(50,50), collider='box')
wall1 = Entity(model='cube', scale=(50, 20, 1), position=(0, 10, 25), color=color.light_gray, texture='white_cube', texture_scale=(50,20))
wall2 = Entity(model='cube', scale=(50, 20, 1), position=(0, 10, -25), color=color.light_gray, texture='white_cube', texture_scale=(50,20))
wall3 = Entity(model='cube', scale=(1, 20, 50), position=(25, 10, 0), color=color.light_gray, texture='white_cube', texture_scale=(1,20))
wall4 = Entity(model='cube', scale=(1, 20, 50), position=(-25, 10, 0), color=color.light_gray, texture='white_cube', texture_scale=(1,20))
ceiling = Entity(model='plane', scale=(50, 1, 50), position=(0, 20, 0), color=color.light_gray, texture='white_cube', texture_scale=(50,50))

Sky()
player = Player()

# --- Run Application ---
setup_logging()
log_event("Application started.")
discover_assets()
discover_textures()

architect_tools = None
if ARCHITECT_MODE_ENABLED:
    try: architect_tools = ArchitectTools()
    except Exception as e: log_event("CRITICAL: Failed to initialize ArchitectTools. Architect mode will be unavailable."); log_error(*sys.exc_info())

load_file = MASTER_SCENE_FILE if os.path.exists(MASTER_SCENE_FILE) else BASE_SCENE_FILE
load_scene(load_file)
if architect_tools: architect_tools.update_all_object_colors()

app.run()


