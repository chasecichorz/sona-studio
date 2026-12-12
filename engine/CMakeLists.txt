# Sona Studio's sound engine: Tracktion Engine (on JUCE), with no window
# of its own. The window (sona-studio, Python) talks to it with one line
# of JSON at a time on its standard input and output.
#
# JUCE_DIR and TRACKTION_DIR are the two source trees; package.nix pins
# both by commit. FST_DIR is FST, the free VST2 header (package.nix says
# why): JUCE wants it as <pluginterfaces/vst2.x/aeffect.h>, so a folder of
# that shape is made here.

cmake_minimum_required(VERSION 3.22)
project(sona-studio-engine VERSION 0.1)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_subdirectory(${JUCE_DIR} juce)
juce_add_modules(
    ALIAS_NAMESPACE tracktion
    ${TRACKTION_DIR}/modules/tracktion_core
    ${TRACKTION_DIR}/modules/tracktion_engine
    ${TRACKTION_DIR}/modules/tracktion_graph)

juce_add_console_app(sona-studio-engine
    PRODUCT_NAME "sona-studio-engine"
    NEEDS_CURL FALSE
    NEEDS_WEB_BROWSER FALSE)

target_sources(sona-studio-engine PRIVATE main.cpp)

set(VST2_HEADERS ${CMAKE_CURRENT_BINARY_DIR}/vst2-headers)
file(MAKE_DIRECTORY ${VST2_HEADERS}/pluginterfaces/vst2.x)
foreach(header aeffect.h aeffectx.h)
    configure_file(${FST_DIR}/fst/${header} ${VST2_HEADERS}/pluginterfaces/vst2.x/${header} COPYONLY)
endforeach()
# One change to fst.h. FST leaves the size of a speaker arrangement's list
# of speakers open ("speakers[]"); JUCE counts on room for eight in it, as
# hosts give it, and asks for less memory than it then writes: every VST2
# plugin was a crash in the scan. With eight, the sizes are as JUCE thinks.
file(READ ${FST_DIR}/fst/fst.h FST_TEXT)
string(FIND "${FST_TEXT}" "t_fstSpeakerProperties speakers[];" FST_AT)
if(FST_AT EQUAL -1)
    message(FATAL_ERROR "fst.h has changed: look again at its speaker arrangement (CMakeLists.txt)")
endif()
string(REPLACE "t_fstSpeakerProperties speakers[];" "t_fstSpeakerProperties speakers[8];" FST_TEXT "${FST_TEXT}")
file(WRITE ${VST2_HEADERS}/pluginterfaces/vst2.x/fst.h "${FST_TEXT}")
target_include_directories(sona-studio-engine PRIVATE ${VST2_HEADERS} ${CLAP_DIR}/include)

target_compile_definitions(sona-studio-engine PRIVATE
    JUCE_PLUGINHOST_VST3=1
    JUCE_PLUGINHOST_VST=1
    JUCE_PLUGINHOST_LV2=1
    JUCE_PLUGINHOST_LADSPA=0
    JUCE_PLUGINHOST_AU=0
    JUCE_MODAL_LOOPS_PERMITTED=1
    JUCE_USE_CURL=0
    JUCE_WEB_BROWSER=0
    JUCE_JACK=1
    JUCE_ALSA=1
    JUCE_STRICT_REFCOUNTEDPOINTER=1
    JUCE_DISPLAY_SPLASH_SCREEN=0
    TRACKTION_ENABLE_TIMESTRETCH_SOUNDTOUCH=1
    TRACKTION_ENABLE_TIMESTRETCH_SIGNALSMITH=1
    TRACKTION_LOG_DEVICES=0
    TRACKTION_LOG_ENABLED=0)

target_link_libraries(sona-studio-engine PRIVATE
    tracktion::tracktion_core
    tracktion::tracktion_engine
    tracktion::tracktion_graph
    juce::juce_audio_devices
    juce::juce_audio_processors
    juce::juce_audio_utils
    juce::juce_recommended_config_flags
    -latomic)

install(TARGETS sona-studio-engine RUNTIME DESTINATION bin)
