# ===============================================================================
# PyfaGauge is a generic Gauge implementation tailored for pyfa (the Python
# Fitting Assistant). It uses the easeOutQuad equation from
# caurina.transitions.Tweener to do animations
#
# ToDo: make SetGradient(<value, color start, color end)
# ToDo: make a solid gradient (not to->from and not dependant on value)
# ToDo: fix 0 range (currently resets range to 0.01, but this causes problems if
#       we really set range at 0.01). Perhaps make it -1 and test percentage as
#       a negativeor something.
# ToDo: possibly devise a way to determine transition percents on init
#       (currently hardcoded)
#
# ===============================================================================

import copy

import wx

from gui.attribute_gauge import GaugeBase
from gui.utils import color as color_utils, draw


_t = wx.GetTranslation

class PyGauge(GaugeBase):
    def __init__(self, parent, font, max_range=100, size=(-1, 30), *args, **kwargs):
        super().__init__(parent, max_range, True, size, *args, **kwargs)
        self._bar_color = None
        self._bar_gradient = None
        self._fraction_digits = 0

        # transition colors used based on how full (or overfilled) the gauge is.
        self.transition_colors = [
            (wx.Colour(191, 191, 191), wx.Colour(96, 191, 0)),  # < 0-100%
            (wx.Colour(191, 167, 96), wx.Colour(255, 191, 0)),  # < 100-101%
            (wx.Colour(255, 191, 0), wx.Colour(255, 128, 0)),  # < 101-103%
            (wx.Colour(255, 128, 0), wx.Colour(255, 0, 0))  # < 103-105%
        ]

        self.font = font
        self.Bind(wx.EVT_ENTER_WINDOW, self.OnWindowEnter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self.OnWindowLeave)

    def OnWindowEnter(self, event):
        self._show_remaining = True
        self.Refresh()

    def OnWindowLeave(self, event):
        self._show_remaining = False
        self.Refresh()

    def GetBarColor(self):
        return self._bar_color

    def SetBarColor(self, color):
        self._bar_color = color

    def SetFractionDigits(self, digits):
        self._fraction_digits = digits

    def GetBarGradient(self):
        if self._bar_gradient is None:
            return None

        return self._bar_gradient[0]

    def SetBarGradient(self, gradient=None):
        if gradient is None:
            self._bar_gradient = None
        else:
            if not isinstance(gradient, list):
                self._bar_gradient = [gradient]
            else:
                self._bar_gradient = list(gradient)

    def OnPaint(self, event):
        dc = wx.AutoBufferedPaintDC(self)
        rect = self.GetClientRect()

        dc.SetBackground(wx.Brush(self.GetBackgroundColour()))
        dc.Clear()

        color = self.GetBackgroundColour()

        dc.SetBrush(wx.Brush(color))
        dc.SetPen(wx.Pen(color))

        dc.DrawRectangle(rect)

        value = self._percentage

        if self._timer:
            if self._timer.IsRunning():
                value = self._anim_value

        if self._border_color:
            dc.SetPen(wx.Pen(self.GetBorderColor()))
            dc.DrawRectangle(rect)
            pad = 1 + self.GetBorderPadding()
            rect.Deflate(pad, pad)

        if self.GetBarColor():
            # if we have a bar color set, then we will use this

            color = self.GetBarColor()
            dc.SetBrush(wx.Brush(color))
            dc.SetPen(wx.Pen(color))

            # calculate width of bar and draw it
            if value > 100:
                w = rect.width
            else:
                w = rect.width * (float(value) / 100)
            r = copy.copy(rect)
            r.width = round(w)
            dc.DrawRectangle(r)
        else:
            # if bar color is not set, then we use pre-defined transitions
            # for the colors based on the percentage value

            # calculate width of bar
            if value > 100:
                w = rect.width
            else:
                w = rect.width * (float(value) / 100)
            r = copy.copy(rect)
            r.width = round(w)

            # determine transition range number and calculate xv (which is the
            # progress between the two transition ranges)
            pv = value
            if pv <= 100:
                xv = pv / 100
                transition = 0
            elif pv <= 101:
                xv = pv - 100
                transition = 1
            elif pv <= 103:
                xv = (pv - 101) / 2
                transition = 2
            elif pv <= 105:
                xv = (pv - 103) / 2
                transition = 3
            else:
                pv = 106
                xv = pv - 100
                transition = -1

            if transition != -1:
                start_color, end_color = self.transition_colors[transition]
                color = color_utils.CalculateTransition(start_color, end_color,
                                                        xv)
            else:
                color = wx.Colour(191, 48, 48)  # dark red

            color_factor = self.gradient_effect / 100
            mid_factor = (self.gradient_effect / 2) / 100

            if self.gradient_effect > 0:
                gradient_color = color_utils.Brighten(color, color_factor)
                gradient_mid = color_utils.Brighten(color, mid_factor)
            else:
                gradient_color = color_utils.Darken(color, color_factor * -1)
                gradient_mid = color_utils.Darken(color, mid_factor * -1)

            # draw bar
            gradient_bitmap = draw.DrawGradientBar(
                r.width,
                r.height,
                gradient_mid,
                color,
                gradient_color
            )
            if gradient_bitmap is not None:
                dc.DrawBitmap(gradient_bitmap, round(r.left), round(r.top))

        # font stuff begins here
        dc.SetFont(self.font)

        # determine shadow position
        r = copy.copy(rect)
        r.left += 1
        r.top += 1

        if self._max_range == 0.01 and self._value > 0:
            format_ = u'\u221e'  # infinity symbol
            # drop shadow
            dc.SetTextForeground(wx.Colour(80, 80, 80))  # dark grey
            dc.DrawLabel(format_, r, wx.ALIGN_CENTER)
            # text
            dc.SetTextForeground(wx.WHITE)
            dc.DrawLabel(format_, rect, wx.ALIGN_CENTER)
        else:
            if not self.GetBarColor() and self._show_remaining:
                # we only do these for gradients with mouse over
                range_ = self._max_range if self._max_range > 0.01 else 0
                value = range_ - self._value
                if value < 0:
                    format_ = _t("{{0:.{0}f}} over").format(self._fraction_digits)
                    value = -value
                else:
                    format_ = _t("{{0:.{0}f}} left").format(self._fraction_digits)

            else:
                format_ = "{{0:.{0}f}}%".format(str(self._fraction_digits))

            # drop shadow
            dc.SetTextForeground(wx.Colour(80, 80, 80))
            dc.DrawLabel(format_.format(value), r, wx.ALIGN_CENTER)
            # text
            dc.SetTextForeground(wx.WHITE)
            dc.DrawLabel(format_.format(value), rect, wx.ALIGN_CENTER)
