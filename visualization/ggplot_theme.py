from plotnine import theme_light, theme, element_text, element_rect, element_line

def mytheme(**kwargs):
    return theme_light() +\
           theme(strip_text_x=element_text(color = "0.2", size = 8, margin = {'t':3, 'b':1, 'l':0, 'r':0, 'units': "pt"}),
                 strip_text_y = element_text(color = "0.2", size = 8, margin = {'t':0, 'b':0, 'l':1, 'r':3, 'units': "pt"}),
                 strip_background = element_rect(color = "0.5", fill = "0.95"),
                 panel_grid_minor = element_line(color = "0.86", linetype = "dotted"),
                 panel_grid_major = element_line(color = "0.82", linetype = "dotted"),
                 legend_key = element_rect(fill = "0.95", colour = "0.85", size = 0.25),
                 legend_margin = 0,
                 **kwargs)